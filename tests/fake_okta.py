"""A stand-in for Okta that signs real tokens, so tests need no Okta account."""

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth.okta_logins import OktaLogin


def createPrivateKey() -> rsa.RSAPrivateKey:
    """Create an RSA key for signing test tokens.

    Returns:
        A new private key.
    """
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def refuseValue(reason: str) -> httpx.Response:
    """Build Okta's answer to a value that it doesn't accept.

    Args:
        reason: Okta's explanation.

    Returns:
        Status 400 with the explanation.
    """
    errorCauses = [{"errorSummary": reason}]
    return httpx.Response(400, json={"errorCode": "E0000001", "errorCauses": errorCauses})


@dataclass
class FakeOkta:
    """One application and one authorization server for both logins, like the real setup."""

    oktaLogins: tuple[OktaLogin, ...]
    keys: dict[str, rsa.RSAPrivateKey] = field(default_factory=dict)
    pendingCodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    isReachable: bool = True
    keyDownloads: int = 0
    signUpKey: rsa.RSAPrivateKey = field(default_factory=createPrivateKey)
    people: list[dict[str, Any]] = field(default_factory=list)
    usedProofs: list[str] = field(default_factory=list)
    refusal: httpx.Response | None = None

    def signToken(self, oktaLogin: OktaLogin, claims: dict[str, Any], signingIssuer: str = "") -> str:
        """Sign claims the way the server would.

        Args:
            oktaLogin: The login that issues the token.
            claims: The token claims.
            signingIssuer: Sign with another issuer's key instead, to forge a token.

        Returns:
            The encoded token.
        """
        key = self.keys.setdefault(signingIssuer or oktaLogin.issuer, createPrivateKey())
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "blog-key"})

    def createAccessToken(
        self, oktaLogin: OktaLogin, userId: str = "00u1", signingIssuer: str = "", **changes: Any
    ) -> str:
        """Create an access token, valid unless changes break it.

        Args:
            oktaLogin: The login that issues the token.
            userId: The Okta user ID.
            signingIssuer: Sign with this issuer's key instead.
            **changes: Claims to replace. None removes a claim.

        Returns:
            The encoded token.
        """
        now = int(time.time())
        claims = {
            "iss": oktaLogin.issuer,
            "aud": oktaLogin.audience,
            "cid": oktaLogin.clientId,
            "uid": userId,
            "sub": f"{userId}@example.com",
            "iat": now,
            "exp": now + 3600,
            "scp": oktaLogin.scopes.split(),
            "groups": ["Everyone", oktaLogin.requiredGroup] if oktaLogin.requiredGroup else ["Everyone"],
            **changes,
        }
        kept = {name: value for name, value in claims.items() if value is not None}
        return self.signToken(oktaLogin, kept, signingIssuer)

    def approveLogin(self, authorizationUrl: str, userId: str = "00u1", **idChanges: Any) -> dict[str, str]:
        """Act as a person who signs in at the authorization address.

        Args:
            authorizationUrl: The address the blog redirected to.
            userId: The Okta user ID.
            **idChanges: ID token claims to replace.

        Returns:
            The callback parameters: code and state.
        """
        query = {name: values[0] for name, values in parse_qs(urlsplit(authorizationUrl).query).items()}
        oktaLogin = next(
            oktaLogin for oktaLogin in self.oktaLogins if oktaLogin.scopes == query["scope"]
        )
        code = f"code-{len(self.pendingCodes)}"
        self.pendingCodes[code] = {
            "oktaLogin": oktaLogin,
            "query": query,
            "userId": userId,
            "idChanges": idChanges,
        }
        return {"code": code, "state": query["state"]}

    def handleRequest(self, request: httpx.Request) -> httpx.Response:
        """Answer the blog's calls to Okta.

        Args:
            request: The outgoing request.

        Returns:
            Okta's answer.

        Raises:
            httpx.ConnectError: If the fake is set to unreachable.
        """
        if not self.isReachable:
            raise httpx.ConnectError("Unreachable", request=request)
        address = str(request.url)
        if address == "https://okta.test/oauth2/v1/token":
            return self.answerSignUpTokenRequest(request)
        if address == "https://okta.test/api/v1/users?activate=true":
            return self.answerNewPerson(request)
        oktaLogin = next(
            oktaLogin for oktaLogin in self.oktaLogins if address.startswith(oktaLogin.issuer + "/")
        )
        if address == oktaLogin.buildEndpointUrl("keys"):
            self.keyDownloads += 1
            self.keys.setdefault(oktaLogin.issuer, createPrivateKey())
            publicKey = json.loads(
                jwt.algorithms.RSAAlgorithm.to_jwk(self.keys[oktaLogin.issuer].public_key())
            )
            return httpx.Response(
                200, json={"keys": [{**publicKey, "kid": "blog-key", "use": "sig"}]}
            )
        if address == oktaLogin.buildEndpointUrl("token"):
            return self.answerTokenRequest(oktaLogin, request)
        if address == oktaLogin.buildEndpointUrl("userinfo"):
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            userId = jwt.decode(token, options={"verify_signature": False})["uid"]
            name = self.names.get(userId, f"Person {userId}")
            return httpx.Response(
                200, json={"sub": userId, "name": name, "email": f"{userId}@mail.example.com"}
            )
        return httpx.Response(404)

    def exportSignUpKey(self) -> str:
        """Write the private key of the sign-up in the format that Okta's Admin Console uses.

        Returns:
            The private key as JSON.
        """
        keyData = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.signUpKey))
        return json.dumps({**keyData, "kid": "signup-key"})

    def answerSignUpTokenRequest(self, request: httpx.Request) -> httpx.Response:
        """Check the proof of the sign-up application as strictly as Okta does.

        Args:
            request: The outgoing request.

        Returns:
            A token, or status 401 when the proof is wrong.
        """
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        proof = form["client_assertion"]
        try:
            claims = jwt.decode(
                proof,
                self.signUpKey.public_key(),
                algorithms=["RS256"],
                audience=str(request.url),
                issuer="signup-client",
                options={"require": ["exp", "sub", "jti"]},
            )
        except jwt.PyJWTError:
            return httpx.Response(401, json={"error": "invalid_client"})
        isCorrect = (
            claims["sub"] == "signup-client"
            and claims["exp"] <= time.time() + 3600
            and claims["jti"] not in self.usedProofs
            and jwt.get_unverified_header(proof)["kid"] == "signup-key"
            and form["grant_type"] == "client_credentials"
            and form["scope"] == "okta.users.manage"
            and form["client_assertion_type"] == "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
        )
        if not isCorrect:
            return httpx.Response(401, json={"error": "invalid_client"})
        self.usedProofs.append(claims["jti"])
        return httpx.Response(200, json={"access_token": "signup-token", "token_type": "Bearer"})

    def answerNewPerson(self, request: httpx.Request) -> httpx.Response:
        """Create a person, or refuse an email address that is already used.

        Args:
            request: The outgoing request.

        Returns:
            The new person, or Okta's refusal.
        """
        if request.headers.get("authorization") != "Bearer signup-token":
            return httpx.Response(401, json={"errorCode": "E0000011"})
        if self.refusal is not None:
            return self.refusal
        person = json.loads(request.content)
        for existingPerson in self.people:
            if existingPerson["profile"]["login"] == person["profile"]["login"]:
                return refuseValue("login: An object with this field already exists in the current organization")
        self.people.append(person)
        return httpx.Response(200, json={"id": f"new{len(self.people)}", "status": "ACTIVE"})

    def answerTokenRequest(self, oktaLogin: OktaLogin, request: httpx.Request) -> httpx.Response:
        """Check a code exchange as strictly as Okta does.

        Args:
            oktaLogin: Either login, because both share the application.
            request: The outgoing request.

        Returns:
            Tokens, or status 400 or 401 when a check fails.
        """
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        credentials = base64.b64encode(f"{oktaLogin.clientId}:{oktaLogin.clientSecret}".encode()).decode()
        if request.headers.get("authorization") != f"Basic {credentials}":
            return httpx.Response(401, json={"error": "invalid_client"})
        # Both logins share this address, so the code tells which login it belongs to.
        login = self.pendingCodes.pop(form.get("code", ""), None)
        digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if (
            login is None
            or login["query"]["code_challenge"] != challenge
            or login["query"]["redirect_uri"] != form.get("redirect_uri")
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        oktaLogin = login["oktaLogin"]
        now = int(time.time())
        idClaims = {
            "iss": oktaLogin.issuer,
            "aud": oktaLogin.clientId,
            "sub": login["userId"],
            "nonce": login["query"]["nonce"],
            "auth_time": now,
            "iat": now,
            "exp": now + 3600,
            **login["idChanges"],
        }
        groups = idClaims.pop("accessGroups", None)
        changes = {"groups": groups} if groups is not None else {}
        return httpx.Response(
            200,
            json={
                "access_token": self.createAccessToken(oktaLogin, login["userId"], **changes),
                "id_token": self.signToken(oktaLogin, idClaims),
                "token_type": "Bearer",
                "expires_in": 3600,
            },
        )
