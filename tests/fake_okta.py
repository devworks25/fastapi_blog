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


@dataclass
class FakeOkta:
    """One application and one authorization server for all logins, like the real setup."""

    oktaLogins: tuple[OktaLogin, ...]
    keys: dict[str, rsa.RSAPrivateKey] = field(default_factory=dict)
    pendingCodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    isReachable: bool = True
    keyDownloads: int = 0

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
            "grantType": "authorization_code",
            "oktaLogin": oktaLogin,
            "query": query,
            "userId": userId,
            "idChanges": idChanges,
        }
        return {"code": code, "state": query["state"]}

    def approveSignUpForm(self, signUpForm: dict[str, Any], userId: str = "00u1") -> dict[str, str]:
        """Act as a person who completes Okta's form in the React app.

        Args:
            signUpForm: The values that the blog gave the form.
            userId: The Okta user ID.

        Returns:
            The callback parameters: interaction_code and state.
        """
        oktaLogin = next(
            oktaLogin for oktaLogin in self.oktaLogins if oktaLogin.scopes.split() == signUpForm["scopes"]
        )
        code = f"interaction-{len(self.pendingCodes)}"
        self.pendingCodes[code] = {
            "grantType": "interaction_code",
            "oktaLogin": oktaLogin,
            "query": signUpForm,
            "userId": userId,
            "idChanges": {},
        }
        return {"interaction_code": code, "state": signUpForm["state"]}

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

    def answerTokenRequest(self, oktaLogin: OktaLogin, request: httpx.Request) -> httpx.Response:
        """Check a code exchange as strictly as Okta does.

        Args:
            oktaLogin: Any login, because all share the application.
            request: The outgoing request.

        Returns:
            Tokens, or status 400 or 401 when a check fails.
        """
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        credentials = base64.b64encode(f"{oktaLogin.clientId}:{oktaLogin.clientSecret}".encode()).decode()
        if request.headers.get("authorization") != f"Basic {credentials}":
            return httpx.Response(401, json={"error": "invalid_client"})
        # All logins share this address, so the code tells which login it belongs to.
        grantType = form["grant_type"]
        codeField = {"authorization_code": "code", "interaction_code": "interaction_code"}[grantType]
        login = self.pendingCodes.pop(form.get(codeField, ""), None)
        digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if (
            login is None
            or login["grantType"] != grantType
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
