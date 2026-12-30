# Okta setup, step by step

This guide starts with no Okta account and ends with a working blog user sign-in and administrator sign-in on your own computer.

## One account, one application

You need **one Okta account**, and in it **one application** and **one authorization server**. Blog users and administrators share them, and you manage everyone in the same Admin Console.

| In Okta | Value |
|---|---|
| Application | `FastAPI Blog` |
| Authorization server | `Blog` |
| Audience | `api://blog` |
| Group for administrators | `blog-admins` |
| Scope for administrators | `blog.admin` |

The blog still has two sign-in addresses:

| | Blog users | Administrators |
|---|---|---|
| Sign-in address | `http://localhost:8000/auth/user/login` | `http://localhost:8000/auth/admin/login` |
| Callback address | `http://localhost:8000/auth/user/callback` | `http://localhost:8000/auth/admin/callback` |
| Who may sign in | Everyone | Members of `blog-admins` |

A scope is a permission that is written into a token. Only the administrator sign-in asks for `blog.admin`, and Okta only gives it to members of `blog-admins`. The blog checks both the scope and the group, so a blog user's token never works for an administrator endpoint.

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

## Step 4: Create the application

1. Go to **Applications and Resources > Applications** and click **Create App Integration**.
2. If Okta offers a choice of experiences, choose **Classic experience**.
3. Choose **OIDC - OpenID Connect**, then **Web Application**, and click **Next**.
4. Fill in the form:

   | Field | Value |
   |---|---|
   | App integration name | `FastAPI Blog` |
   | Grant type | **Authorization Code** only |
   | Sign-in redirect URIs | Add both: `http://localhost:8000/auth/user/callback` and `http://localhost:8000/auth/admin/callback` |
   | Sign-out redirect URIs | Remove any value. The blog doesn't use it. |
   | Assignments | The option for everyone in your organization |

5. Click **Save**.
6. On the **General** tab, find **Client Credentials** and click **Edit**.
7. Set **Client authentication** to **Client secret**, switch on **Proof Key for Code Exchange (PKCE)**, and click **Save**.

**Check:** the **General** tab shows a **Client ID**, a client secret and both redirect addresses. Leave this page open, because you need the ID and the secret in step 8.

## Step 5: Create the authorization server

An authorization server creates the tokens that the blog checks.

1. Go to **Security > API**. On the **Authorization Servers** tab, click **Add Authorization Server**.
2. Enter the name `Blog` and the default audience `api://blog`. Click **Save**.

Okta lists the feature behind this, API Access Management, [as part of the free plan](https://developer.okta.com/docs/reference/org-defaults/). If you can't add a server, see [If you can't add an authorization server](#if-you-cant-add-an-authorization-server).

**Check:** the server **Blog** is in the list and is active.

## Step 6: Add the administrator scope and the groups claim

### Add the scope

1. Open the server **Blog**, go to the **Scopes** tab and click **Add Scope**.
2. Enter the name `blog.admin`, exactly like this. Enter `Manage the blog` as display phrase and description.
3. Leave the options for user consent and default scope off. If it were a default scope, tokens could contain it without asking.
4. Click **Create**.

### Add the claim

The blog looks for the group inside the administrator's token. This claim puts it there.

1. On the same server, open the **Claims** tab and click **Add Claim**.
2. Fill in the form:

   | Field | Value |
   |---|---|
   | Name | `groups` |
   | Include in token type | **Access Token** |
   | Value type | **Groups** |
   | Filter | **Equals**, then `blog-admins` |
   | Include in | **Any scope** |

3. Click **Create**.

**Check:** `blog.admin` is on the **Scopes** tab, and `groups` is on the **Claims** tab.

## Step 7: Add the access policy with two rules

The rules decide who gets which scope. Without them, Okta refuses every sign-in.

1. On the server **Blog**, go to **Access Policies** and click **Add Policy**.
2. Enter the name `Blog sign-in` and any description.
3. Choose **The following clients** and select **FastAPI Blog**. Click **Create Policy**.
4. Click **Add Rule**, fill in the first rule, and click **Create Rule**. Then do the same for the second one:

   | Field | First rule | Second rule |
   |---|---|---|
   | Rule name | `Administrators` | `Blog users` |
   | Grant type | **Authorization Code** | **Authorization Code** |
   | User is | **Assigned the app and a member of one of the following**, then the group `blog-admins` | **Any user assigned the app** |
   | Scopes requested | **The following scopes**: `openid`, `profile`, `email`, `blog.admin` | **The following scopes**: `openid`, `profile`, `email` |
   | Access token lifetime | 1 hour | 1 hour |

Don't choose **Any scopes** in the second rule. Okta would then give `blog.admin` to everyone. The blog would still refuse them because of the missing group, but you would lose one of the two protections.

Someone you remove from the group keeps access until their token expires, so keep the lifetime short.

**Check:** the policy and both rules are shown as active.

### Look at a token before you continue

1. On the same server, open the **Token Preview** tab.
2. Choose the client **FastAPI Blog**, the grant type **Authorization Code**, your own user, and the scopes `openid`, `profile`, `email` and `blog.admin`.
3. Create the preview and look at the access token.

**Check:** the preview contains `"groups": ["blog-admins"]` and `"aud": "api://blog"`, and `scp` contains `blog.admin`. Then choose the test user instead of yourself. Okta must refuse the preview, because the test user isn't an administrator.

## Step 8: Put the values in .env

Open the file `.env` in the project folder and add these lines at the end. If some of them are already there, fill those in instead of adding them twice.

```bash
OKTA_ISSUER=
OKTA_AUDIENCE=api://blog
OKTA_CLIENT_ID=
OKTA_CLIENT_SECRET=
OKTA_ADMIN_GROUP=blog-admins
```

| Value | Where to find it |
|---|---|
| `OKTA_ISSUER` | **Security > API > Blog > Settings**, field **Issuer** |
| `OKTA_CLIENT_ID`, `OKTA_CLIENT_SECRET` | Application **FastAPI Blog**, tab **General** |

An issuer looks like `https://your-org.okta.com/oauth2/aus1a2b3c4d5e6f7g8h9`. Copy it with the `/oauth2/...` part. The address without that part belongs to a different Okta server, and its tokens don't work here.

Keep the secret in `.env` only. Git ignores that file. Don't paste it into a chat or an email.

**Check:** add `/.well-known/openid-configuration` to the end of the issuer and open that address in a browser. It shows JSON, and its `issuer` value is exactly what you put in `.env`.

## Step 9: Restart the blog

In a terminal, go to the project folder and run:

```bash
docker compose up -d
docker compose exec fastapi printenv OKTA_ISSUER OKTA_CLIENT_ID
```

The first command restarts the blog with the new settings.

**Check:** the second command prints your issuer and your client ID. If the blog doesn't start, run `docker compose logs fastapi`. The last lines name the wrong setting.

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

## Step 14: Let new users sign up

You need this step only when your frontend has a sign-up form. The form sends the values to the blog, and the blog creates the person in Okta. For that, the blog gets a second, small application. It may only add people to one group, so its key can't be used to create an administrator.

The blog's sign-in application stays as it is.

### The group for blog users

1. Go to **Directory > Groups**. If there is no group for blog users yet, add one with the name `blog-users`.
2. Open the group. The last part of the address in your browser is its ID, which starts with `00g`. Copy it for later.
3. In the application **FastAPI Blog**, open the tab **Assignments** and check that this group is assigned. If the second access rule from step 7 names groups, it must include this group.

### The application

1. Go to **Applications and Resources > Applications** and click **Create App Integration**.
2. Choose **API Services**, click **Next**, enter the name `Blog sign-up` and click **Save**.
3. On the tab **General**, under **Client Credentials**, click **Edit** and choose **Public key / Private key**.
4. Choose **Save keys in Okta**, click **Add key**, then **Generate new key**.
5. Under **Private key**, keep the format **JSON** and click **Copy to clipboard**. Okta shows this key only once. Click **Done**, then **Save**.
6. Under **General Settings**, click **Edit** and clear the checkbox for **Proof of possession** (DPoP). Click **Save**. The blog doesn't support this extra check. Change it only for this application.
7. On the tab **Okta API Scopes**, grant `okta.users.manage` and nothing else.

### Its permissions

1. Go to **Security > Administrators > Resources** and click **Create new resource set**. Name it `Blog users`.
2. Add the resource type **Users** and choose the group `blog-users`. Then add the type **Groups** and choose the same group. Don't select **Constrain to all users** or **Constrain to all groups**. Click **Create**.
3. On the tab **Roles**, create the role `Blog sign-up` with exactly these permissions:
   - **Create users**
   - **Edit users' group membership**
   - **Manage group membership**
4. Open the application **Blog sign-up**, go to the tab **Admin Roles** and add an assignment with this role and this resource set. If Okta already gave the application another role, such as Super Administrator, remove that one.

### Make people confirm their email address

A person created this way hasn't proved that the email address is theirs. Let Okta ask for that at the first sign-in:

1. Go to **Security > Authenticators > Enrollment** and open the policy that applies to blog users.
2. Set **Email** to **Required**.
3. In the application **FastAPI Blog**, check that the sign-in policy asks for two factors.

### Put the values in .env

```bash
OKTA_SIGNUP_CLIENT_ID=
OKTA_SIGNUP_PRIVATE_KEY='{"kty":"RSA", ...}'
OKTA_USER_GROUP_ID=
```

Paste the whole private key between the single quotes. It may have several lines. Treat it like a password: never put it in a chat, an email or the React app. Then run `docker compose up -d fastapi`.

### Try it

```bash
curl -i http://localhost:8000/auth/user/signup \
  -H "Content-Type: application/json" \
  -d '{"first_name": "Asha", "last_name": "Rao", "email": "PUT-AN-ADDRESS-YOU-CAN-READ", "password": "CHOOSE-ONE", "confirm_password": "CHOOSE-ONE"}'
```

**Check:** the answer starts with `HTTP/1.1 201 Created`. The person is in **Directory > People** and in the group `blog-users`, and in no administrator group. Sign in at http://localhost:8000/auth/user/login as this person. Okta must ask for a code from the email address before the blog shows a token. If it doesn't, check the two email settings above.

Delete the person in Okta afterwards. The free plan allows only 10 active users, so real visitors need a paid plan.

## If something goes wrong

| What you see | What to do |
|---|---|
| "The user login isn't configured yet" or "The admin login isn't configured yet" | Fill in `OKTA_ISSUER`, `OKTA_CLIENT_ID` and `OKTA_CLIENT_SECRET` in `.env`, then run `docker compose up -d`. |
| Okta says that the `redirect_uri` is wrong | In the application, compare **Sign-in redirect URIs** with the two callback addresses at the top of this guide. Every character must match. |
| "Okta didn't complete the sign-in" | Okta refused the person. Open **Reports > System Log** in Okta for the reason. At the administrator login this is correct for everyone outside `blog-admins`. If you are an administrator, check your membership (step 2), the scope `blog.admin` (step 6) and the first rule (step 7). At the user login, check the second rule, and that the person is assigned to the application. |
| "Okta didn't accept the sign-in" | The client secret in `.env` is wrong. Copy the client ID and the secret again. |
| "The sign-in couldn't be verified" | The issuer and audience must come from the same authorization server. Also check that your computer's clock is right. |
| "This area is for blog administrators only" | The `groups` claim is missing from the token (step 6), or you aren't in `blog-admins` (step 2). |
| "This sign-in is no longer valid" | It took longer than 10 minutes, or the page was reloaded. Start again at the login address. |
| "Okta can't be reached right now" | Check your internet connection and the issuer address in `.env`. |
| "Sign-up isn't configured yet" | Fill in the three values from step 14 and run `docker compose up -d fastapi`. |
| "Sign-up is unavailable right now" | Run `docker compose logs fastapi`. 400 or 401 at the address `/oauth2/v1/token` means a wrong client ID or key, a missing scope, or that the DPoP checkbox is still on. 403 at `/api/v1/users` means that the role, the resource set or the group ID is wrong. |
| 401 with a new token | The token was copied incompletely or with its quotation marks, or it belongs to the other login. |

## If you can't add an authorization server

Use the server named `default`, which already exists.

1. Skip step 5. Open **Security > API > default** instead, and do steps 6 and 7 there.
2. On **Access Policies**, deactivate the policy that was already there. It gives every scope to everyone, `blog.admin` included.
3. In step 8, copy the issuer and the audience from the **Settings** tab of this server. The issuer ends with `/oauth2/default`, and the audience is usually `api://default`.

## When the blog gets a public address

1. Set `BASE_URL` in `.env` to the public address, such as `https://blog.example.com`.
2. In the application, add both callbacks with that address to **Sign-in redirect URIs**, for example `https://blog.example.com/auth/user/callback` and `https://blog.example.com/auth/admin/callback`.
3. Run `docker compose up -d`.

## Okta's own documentation

- [Set up your org](https://developer.okta.com/docs/guides/set-up-org/main/)
- [Create OpenID Connect app integrations](https://help.okta.com/en-us/content/topics/apps/apps_app_integration_wizard_oidc.htm)
- [Create an authorization server](https://developer.okta.com/docs/guides/customize-authz-server/main/)
- [Create an API Services application](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/main/)
- [Permissions of an administrator role](https://help.okta.com/oie/en-us/content/topics/security/custom-admin-role/about-role-permissions.htm)
- [Add a groups claim](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)
