# Okta setup, step by step

This guide starts with no Okta account and ends with a working blog user sign-in and administrator sign-in on your own computer.

## One Okta account for both logins

You need only **one Okta account**. Blog users and administrators are both in it, and you manage them in the same Admin Console.

Inside that account, each login gets its own application and its own authorization server. That keeps the logins apart, so a blog user's token never works for an administrator endpoint.

| | Blog users | Administrators |
|---|---|---|
| Okta account | Your account | The same account |
| Okta application | Blog Web | Blog Admin |
| Authorization server | Blog Users | Blog Admins |
| Audience | `api://blog-user` | `api://blog-admin` |
| Callback address | `http://localhost:8000/auth/user/callback` | `http://localhost:8000/auth/admin/callback` |
| Who may sign in | Everyone | Members of the group `blog-admins` |

Before you start, open http://localhost:8000/health. It should say `healthy`. If it doesn't, follow [section 1 of the setup guide](setup-guide.md#1-start-the-blog) first.

Okta sometimes renames its menus. If a name differs slightly from this guide, look for the closest match.

## Step 1: Create your one Okta account

You do this step only once. Skip it if you already have an Okta account in which you are an administrator. Okta calls such an account an organization, or org.

1. Open https://developer.okta.com/signup/ and choose the **Integrator Free Plan**.
2. Fill in the form with a business email address, such as one from your company or your own domain. Okta [requires one](https://developer.okta.com/docs/reference/org-defaults/) and [refuses Gmail and similar personal addresses](https://devforum.okta.com/t/request-for-okta-integrator-free-plan-access-as-an-independent-developer/35385).
3. Open the email from Okta, click the activation link and set a password.
4. If Okta asks for a second sign-in step, such as the Okta Verify app, follow its instructions.
5. You should now see the **Admin Console**. If you see a page with app tiles instead, click **Admin** in the upper-right corner.

The free plan allows 10 active users. Okta switches the organization off if nobody signs in for 90 days.

**Check:** the left menu shows **Directory**, **Applications and Resources** and **Security**.

## Step 2: Create the administrator group

1. Go to **Directory > Groups** and click **Add group**.
2. Enter the name `blog-admins`, exactly like this and in lowercase. Click **Save**.
3. Open the new group and click **Assign people**.
4. Click the assign button next to your own name, then **Done**.

**Check:** the group's page lists you as a member.

## Step 3: Create a test user

This person is a normal blog user. You need them to prove that a normal user can't get into the administrator area.

1. Go to **Directory > People** and click **Add Person**.
2. Enter a first name, a last name and a username in the form of an email address. Use an address whose mail you can read, because Okta may send a code to it.
3. Under **Activation**, choose **Activate now**.
4. Select **I will set password** and enter a password. Clear **User must change password on first login**.
5. Click **Save**.

Don't add this person to `blog-admins`.

**Check:** the person appears under **Directory > People** as active.

## Step 4: Create the application for blog users

1. Go to **Applications and Resources > Applications** and click **Create App Integration**.
2. If Okta offers a choice of experiences, choose **Classic experience**.
3. Choose **OIDC - OpenID Connect**, then **Web Application**, and click **Next**.
4. Fill in the form:

   | Field | Value |
   |---|---|
   | App integration name | `Blog Web` |
   | Grant type | **Authorization Code** only |
   | Sign-in redirect URIs | `http://localhost:8000/auth/user/callback` |
   | Sign-out redirect URIs | Remove any value. The blog doesn't use it. |
   | Assignments | The option for everyone in your organization |

5. Click **Save**.
6. On the **General** tab, find **Client Credentials** and click **Edit**.
7. Set **Client authentication** to **Client secret**, switch on **Proof Key for Code Exchange (PKCE)**, and click **Save**.

**Check:** the **General** tab shows a **Client ID** and a client secret. Leave this page open, because you need both in step 8.

## Step 5: Create the application for administrators

Repeat step 4 with these values:

| Field | Value |
|---|---|
| App integration name | `Blog Admin` |
| Grant type | **Authorization Code** only |
| Sign-in redirect URIs | `http://localhost:8000/auth/admin/callback` |
| Assignments | **Limit access to selected groups**, then `blog-admins` |

Set the same **Client Credentials** as before.

**Check:** the **Assignments** tab lists the group `blog-admins`, and the client ID differs from the one of Blog Web.

## Step 6: Create the authorization server for blog users

An authorization server creates the tokens that the blog checks.

### Create the server

1. Go to **Security > API**. On the **Authorization Servers** tab, click **Add Authorization Server**.
2. Enter the name `Blog Users` and the default audience `api://blog-user`. Click **Save**.

Okta lists the feature behind this, API Access Management, [as part of the free plan](https://developer.okta.com/docs/reference/org-defaults/). If you can't add a server, continue with [Only one authorization server](#only-one-authorization-server).

### Add the access policy and its rule

Without a policy and a rule, Okta refuses every sign-in.

1. Open the server **Blog Users**, go to **Access Policies** and click **Add Policy**.
2. Enter the name `Blog Web only` and any description.
3. Choose **The following clients** and select **Blog Web**. Click **Create Policy**.
4. Click **Add Rule** and fill in the form:

   | Field | Value |
   |---|---|
   | Rule name | `Blog users` |
   | Grant type | **Authorization Code** |
   | User is | **Any user assigned the app** |
   | Scopes requested | **The following scopes**: `openid`, `profile`, `email` |
   | Access token lifetime | 1 hour |

5. Click **Create Rule**.

**Check:** the policy and the rule are both shown as active.

## Step 7: Create the authorization server for administrators

### Create the server and its policy

Repeat step 6 with these values:

| Field | Value |
|---|---|
| Server name | `Blog Admins` |
| Default audience | `api://blog-admin` |
| Policy name | `Blog Admin only` |
| Policy client | **Blog Admin** |
| Rule name | `Blog administrators` |
| Grant type | **Authorization Code** |
| User is | **Assigned the app and a member of one of the following**, then the group `blog-admins` |
| Scopes requested | `openid`, `profile`, `email` |
| Access token lifetime | 1 hour |

Someone you remove from the group keeps access until their token expires, so keep the lifetime short.

### Add the groups claim

The blog looks for the group inside the administrator's token. This step puts it there.

1. On the server **Blog Admins**, open the **Claims** tab and click **Add Claim**.
2. Fill in the form:

   | Field | Value |
   |---|---|
   | Name | `groups` |
   | Include in token type | **Access Token** |
   | Value type | **Groups** |
   | Filter | **Equals**, then `blog-admins` |
   | Include in | **Any scope** |

3. Click **Create**.

### Look at the token before you continue

1. On the same server, open the **Token Preview** tab.
2. Choose the client **Blog Admin**, the grant type **Authorization Code**, your own user, and the scopes `openid`, `profile` and `email`.
3. Create the preview and look at the access token.

**Check:** the preview contains `"groups": ["blog-admins"]` and `"aud": "api://blog-admin"`. If `groups` is missing, compare the claim with the table above and your membership with step 2.

## Step 8: Put the values in .env

Open the file `.env` in the project folder and add these lines at the end. If some of them are already there, fill those in instead of adding them twice.

```bash
OKTA_USER_ISSUER=
OKTA_USER_AUDIENCE=api://blog-user
OKTA_USER_CLIENT_ID=
OKTA_USER_CLIENT_SECRET=
OKTA_ADMIN_ISSUER=
OKTA_ADMIN_AUDIENCE=api://blog-admin
OKTA_ADMIN_CLIENT_ID=
OKTA_ADMIN_CLIENT_SECRET=
OKTA_ADMIN_GROUP=blog-admins
```

| Value | Where to find it |
|---|---|
| `OKTA_USER_ISSUER` | **Security > API > Blog Users > Settings**, field **Issuer** |
| `OKTA_USER_CLIENT_ID`, `OKTA_USER_CLIENT_SECRET` | Application **Blog Web**, tab **General** |
| `OKTA_ADMIN_ISSUER` | **Security > API > Blog Admins > Settings**, field **Issuer** |
| `OKTA_ADMIN_CLIENT_ID`, `OKTA_ADMIN_CLIENT_SECRET` | Application **Blog Admin**, tab **General** |

An issuer looks like `https://your-org.okta.com/oauth2/aus1a2b3c4d5e6f7g8h9`. Copy it with the `/oauth2/...` part. The address without that part belongs to a different Okta server, and its tokens don't work here.

Both issuers begin with the same `https://your-org.okta.com`, because both logins are in one account. Only the part after `/oauth2/` differs.

Keep the secrets in `.env` only. Git ignores that file. Don't paste secrets into a chat or an email.

**Check:** add `/.well-known/openid-configuration` to the end of each issuer and open both addresses in a browser. Each one shows JSON, and its `issuer` value is exactly what you put in `.env`.

## Step 9: Restart the blog

In a terminal, go to the project folder and run:

```bash
docker compose up -d
docker compose exec fastapi printenv OKTA_USER_ISSUER OKTA_ADMIN_ISSUER
```

The first command restarts the blog with the new settings.

**Check:** the second command prints your two issuers. If the blog doesn't start, run `docker compose logs fastapi`. The last lines name the wrong setting.

## Step 10: Sign in as a blog user

1. Open a private browser window, so that your own Okta sign-in doesn't get in the way.
2. Go to http://localhost:8000/auth/user/login. Okta's sign-in page appears.
3. Sign in as the test user from step 3. The first time, Okta may ask you to set up a second sign-in step.
4. The browser returns to the blog and shows JSON like this:

   ```json
   {"access_token": "eyJ...", "token_type": "Bearer", "expires_in": 3600, "role": "user", "display_name": "Test User"}
   ```

5. Copy the value of `access_token`, without the quotation marks. On a Mac, save it in the terminal with this command, which reads the clipboard:

   ```bash
   USER_TOKEN=$(pbpaste)
   ```

6. Ask the blog who you are:

   ```bash
   curl http://localhost:8000/api/v1/me -H "Authorization: Bearer $USER_TOKEN"
   ```

**Check:** the answer shows the test user's email and `"role":"user"`.

## Step 11: Sign in as an administrator

1. Close the private window and open a new one. Go to http://localhost:8000/auth/admin/login.
2. Sign in as yourself. Okta always asks for your password here, even if you are already signed in.
3. The JSON now says `"role": "admin"`. Copy the new `access_token` and save it in the same terminal:

   ```bash
   ADMIN_TOKEN=$(pbpaste)
   ```

4. Ask for the administrator profile:

   ```bash
   curl http://localhost:8000/api/v1/admin/me -H "Authorization: Bearer $ADMIN_TOKEN"
   ```

**Check:** the answer shows your email and `"role":"admin"`.

## Step 12: Prove that the logins are separate

Run these two commands. Each one sends a token to the wrong area.

```bash
curl -i http://localhost:8000/api/v1/admin/me -H "Authorization: Bearer $USER_TOKEN"
curl -i http://localhost:8000/api/v1/me -H "Authorization: Bearer $ADMIN_TOKEN"
```

**Check:** both answers start with `HTTP/1.1 401 Unauthorized`.

Now open a new private window, go to http://localhost:8000/auth/admin/login and sign in as the test user.

**Check:** you get an error and no `access_token`. The test user isn't an administrator, so this is correct.

## Step 13: Write a post and a comment

This last step uses both logins together. The administrator publishes a post, and the test user comments on it.

```bash
curl http://localhost:8000/api/v1/admin/posts \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "My first post", "content": "Hello!", "publish": true}'

curl http://localhost:8000/api/v1/posts/my-first-post/comments \
  -H "Authorization: Bearer $USER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"body": "Nice post!"}'
```

**Check:** http://localhost:8000/api/v1/posts/my-first-post/comments shows the comment. Okta is now completely set up.

A token works for one hour. After that you get 401. Sign in again to get a new one.

## If something goes wrong

| What you see | What to do |
|---|---|
| "The user login isn't configured yet" or "The admin login isn't configured yet" | Fill in the issuer, client ID and secret of that login in `.env`, then run `docker compose up -d`. |
| Okta says that the `redirect_uri` is wrong | In the application, compare **Sign-in redirect URIs** with the callback address in the first table. Every character must match. |
| "Okta didn't complete the sign-in" | Okta refused the person. Open **Reports > System Log** in Okta for the reason. `no_matching_policy` means that the access policy or its rule is missing, inactive or for another application (steps 6 and 7). Otherwise check that the person is assigned to the application. |
| "Okta didn't accept the sign-in" | The client secret in `.env` doesn't belong to the client ID. Copy both again from the same application. |
| "The sign-in couldn't be verified" | The issuer and audience must come from the same authorization server. Also check that your computer's clock is right. |
| "This area is for blog administrators only" | The `groups` claim is missing from the token (step 7), or you aren't in `blog-admins` (step 2). |
| "This sign-in is no longer valid" | It took longer than 10 minutes, or the page was reloaded. Start again at the login address. |
| "Okta can't be reached right now" | Check your internet connection and the issuer address in `.env`. |
| 401 with a new token | The token was copied incompletely or with its quotation marks, or it belongs to the other login. |
| The app doesn't start and names `CLIENT_ID` | Both logins have the same client ID. Each needs its own application. |

## Only one authorization server

Use this section only if Okta doesn't let you add authorization servers. Both logins then share the server named `default`.

This is weaker. Only the client ID and the administrator group keep the logins apart, and no longer the issuer, the signing key and the audience.

1. Skip creating the two servers in steps 6 and 7. Open **Security > API > default** instead.
2. Add both policies with their rules from steps 6 and 7 to this server. Move both above any other policy, because Okta uses the first one that matches.
3. Add the `groups` claim from step 7 to this server.
4. In step 8, use these values. The issuer and audience are on the server's **Settings** tab.

   ```bash
   OKTA_USER_ISSUER=https://your-org.okta.com/oauth2/default
   OKTA_ADMIN_ISSUER=https://your-org.okta.com/oauth2/default
   OKTA_USER_AUDIENCE=api://default
   OKTA_ADMIN_AUDIENCE=api://default
   OKTA_ALLOW_SHARED_ISSUER=true
   ```

5. Continue with step 9.

## When the blog gets a public address

1. Set `BASE_URL` in `.env` to the public address, such as `https://blog.example.com`.
2. In both applications, add the callback with that address to **Sign-in redirect URIs**, for example `https://blog.example.com/auth/user/callback`.
3. Run `docker compose up -d`.

## Okta's own documentation

- [Set up your org](https://developer.okta.com/docs/guides/set-up-org/main/)
- [Create OpenID Connect app integrations](https://help.okta.com/en-us/content/topics/apps/apps_app_integration_wizard_oidc.htm)
- [Create an authorization server](https://developer.okta.com/docs/guides/customize-authz-server/main/)
- [Add a groups claim](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)
