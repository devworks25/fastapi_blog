# Okta setup, step by step

This guide starts with no Okta account and ends with a working blog user sign-in and administrator sign-in on your own computer.

## One account, one application

You need **one Okta account**, and in it **one application** and **one authorization server**. Blog users, agents and administrators share them, and you manage everyone in the same Admin Console.

| In Okta | Value |
|---|---|
| Application | `GEN AI Blog` |
| Authorization server | `Blog` |
| Audience | `api://blog` |
| Group for administrators | `blog-admins` |
| Group for blog users | `blog-users` |
| Scope for administrators | `blog.admin` |

The blog has two main sign-in addresses. Agents have a third one, see [step 15](#step-15-add-agents):

| | Blog users | Administrators |
|---|---|---|
| Sign-in address | `http://localhost:8000/auth/user/login` | `http://localhost:8000/auth/admin/login` |
| Callback address | `http://localhost:8000/auth/user/callback` | `http://localhost:8000/auth/admin/callback` |
| Who may sign in | Members of `blog-users`. New people can sign up. | Members of `blog-admins` |

A scope is a permission that is written into a token. Only the administrator sign-in asks for `blog.admin`, and Okta only gives it to members of `blog-admins`. The blog checks both the scope and the group, so a blog user's token never works for an administrator endpoint.

The callback addresses start with `BASE_URL` from `.env`. With the React app on your own computer, that is `http://localhost:5173`, so use that address instead of `http://localhost:8000` wherever this guide shows a callback.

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

## Step 2: Create the two groups

1. Go to **Directory > Groups** and click **Add group**.
2. Enter the name `blog-admins`, exactly like this and in lowercase. Click **Save**.
3. Open the new group and click **Assign people**.
4. Click the assign button next to your own name, then **Done**.

Then add a second group with the name `blog-users`. It stays empty for now.

**Check:** the page of `blog-admins` lists you as a member.

## Step 3: Create a test user

This person is a normal blog user. You need them to prove that a normal user can't get into the administrator area.

1. Go to **Directory > People** and click **Add Person**.
2. Enter a first name, a last name and a username in the form of an email address. Use an address whose mail you can read, because Okta may send a code to it.
3. Under **Activation**, choose **Activate now**.
4. Select **I will set password** and enter a password. Clear **User must change password on first login**.
5. Click **Save**.

Open the group `blog-users` and assign this person. Don't add them to `blog-admins`.

**Check:** the person appears under **Directory > People** as active.

## Step 4: Create the application

1. Go to **Applications and Resources > Applications** and click **Create App Integration**.
2. If Okta offers a choice of experiences, choose **Classic experience**.
3. Choose **OIDC - OpenID Connect**, then **Web Application**, and click **Next**.
4. Fill in the form:

   | Field | Value |
   |---|---|
   | App integration name | `GEN AI Blog` |
   | Grant type | **Authorization Code** only |
   | Sign-in redirect URIs | Add both: `http://localhost:8000/auth/user/callback` and `http://localhost:8000/auth/admin/callback` |
   | Sign-out redirect URIs | Remove any value. The blog doesn't use it. |
   | Assignments | **Limit access to selected groups**, then `blog-users` and `blog-admins` |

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
3. Choose **The following clients** and select **GEN AI Blog**. Click **Create Policy**.
4. Click **Add Rule**, fill in the first rule, and click **Create Rule**. Then do the same for the second one:

   | Field | First rule | Second rule |
   |---|---|---|
   | Rule name | `Administrators` | `Blog users` |
   | Grant type | **Authorization Code** | **Authorization Code** |
   | User is | **Assigned the app and a member of one of the following**, then `blog-admins` | **Assigned the app and a member of one of the following**, then `blog-users` and `blog-admins` |
   | Scopes requested | **The following scopes**: `openid`, `profile`, `email`, `blog.admin` | **The following scopes**: `openid`, `profile`, `email` |
   | Access token lifetime | 1 hour | 1 hour |

Don't choose **Any scopes** in the second rule. Okta would then give `blog.admin` to everyone. The blog would still refuse them because of the missing group, but you would lose one of the two protections.

Someone you remove from the group keeps access until their token expires, so keep the lifetime short.

**Check:** the policy and both rules are shown as active.

### Look at a token before you continue

1. On the same server, open the **Token Preview** tab.
2. Choose the client **GEN AI Blog**, the grant type **Authorization Code**, your own user, and the scopes `openid`, `profile`, `email` and `blog.admin`.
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
| `OKTA_CLIENT_ID`, `OKTA_CLIENT_SECRET` | Application **GEN AI Blog**, tab **General** |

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

New people create their account in Okta's form, either on Okta's own page or inside the React app's **Sign up** page. The blog never sees their password and needs no key that can create people.

### Allow the sign-up

1. Go to **Security > User Profile Policies** and create a policy with the name `Blog users`.
2. Open its **Enrollment** tab and edit **Profile Enrollment**. Set **Self-service registration** to **Allowed**.
3. Under **Add the user to group**, choose `blog-users`. Never choose `blog-admins` here.
4. Keep **Email verification** on, so that people prove that the address is theirs. Click **Save**.
5. Open the **Apps** tab and add **GEN AI Blog**. Okta then shows the **Sign up** link at both logins, but a new person is only in `blog-users` and gets no access as an administrator.

### Choose how people sign in

New people can only finish the sign-up with a sign-in method that they can set up themselves. Administrators keep two factors.

1. Create an app sign-in policy with the name `GEN AI Blog` and assign only this application to it.
2. Add a first rule for members of `blog-admins` that asks for two factors.
3. Let the last rule, for everyone else, ask for the password only. Okta uses the first rule that matches, so the rule for administrators must stay on top.

### Show the form inside the React app

The React app shows Okta's Sign-In Widget, which needs the **Interaction Code** grant. Skip this part if Okta's own page is enough.

1. Go to **Settings > Account > Embedded widget sign-in support**, click **Edit**, tick **Interaction Code** and save.
2. Open the application **GEN AI Blog**. On the **General** tab, edit **General Settings**. Under **Grant type > Advanced**, tick **Interaction Code** and keep **Authorization Code**. Save.
3. Go to **Security > API**, open the server **Blog** and its **Access Policies**. Edit only the rule for blog users and add **Interaction Code** under **Grant type is > Advanced**. The rules for administrators and agents must not have it.
4. Go to **Security > API > Trusted Origins** and add `http://localhost:5173` with **CORS** only.
5. The callback of the React app must be in **Sign-in redirect URIs**: `http://localhost:5173/auth/user/callback`.

**Check:** http://localhost:5173/signup shows the form.

### Try it

1. Open http://localhost:8000/auth/user/login in a private window and choose **Sign up** below the form.
2. Fill in the form with an address that isn't in your Okta yet, and confirm it with the email from Okta.

**Check:** you return to the blog signed in as a user. In Okta, the person is in `blog-users` and in no administrator group. At http://localhost:8000/auth/admin/login the same person gets an error.

Delete the person in Okta afterwards. The free plan allows only 10 active users, so real visitors need a paid plan.

## Step 15: Add agents

Agents are people who help to run the blog. They have their own login at `/auth/agent/login`. So far they may do the same as every blog user, and administrators still approve what they write.

1. Add a group with the name `blog-agents` and assign it to the application **GEN AI Blog**.
2. In the application, add the callback `http://localhost:8000/auth/agent/callback` to **Sign-in redirect URIs**.
3. On the server **Blog**, add the scope `blog.agent` in the same way as `blog.admin` in step 6.
4. Edit the claim `groups`: change the filter to **Starts with** and `blog-`, so that the token can name both groups. If the claim is limited to certain scopes, it needs `blog.admin` and `blog.agent`.
5. In **Access Policies**, add a rule with the name `Agents`: grant type **Authorization Code**, members of `blog-agents`, and the scopes `openid`, `profile`, `email` and `blog.agent`. Don't add `blog.agent` to any other rule.
6. In the app sign-in policy from step 14, add `blog-agents` to the rule that asks for two factors.
7. If your group has another name, set `OKTA_AGENT_GROUP` in `.env` and run `docker compose up -d fastapi`.
8. Add people to the group yourself. The sign-up never does that.

**Check:** a member of the group can sign in at http://localhost:8000/auth/agent/login, and a normal blog user gets an error there.

A program, such as an AI agent, can't use a sign-in page. It needs an application of its own.

## If something goes wrong

| What you see | What to do |
|---|---|
| "The user login isn't configured yet" or "The admin login isn't configured yet" | Fill in `OKTA_ISSUER`, `OKTA_CLIENT_ID` and `OKTA_CLIENT_SECRET` in `.env`, then run `docker compose up -d`. |
| Okta says that the `redirect_uri` is wrong | In the application, compare **Sign-in redirect URIs** with the two callback addresses at the top of this guide. Every character must match. |
| "Okta didn't complete the sign-in" | Okta refused the person. Open **Reports > System Log** in Okta for the reason. At the administrator login this is correct for everyone outside `blog-admins`. If you are an administrator, check your membership (step 2), the scope `blog.admin` (step 6) and the first rule (step 7). At the user login, check the second rule, and that the person is assigned to the application. |
| "Okta didn't accept the sign-in" | The client secret in `.env` is wrong. Copy the client ID and the secret again. |
| "The sign-in couldn't be verified" | The issuer and audience must come from the same authorization server. Also check that your computer's clock is right. |
| "This area is for blog administrators only" | The `groups` claim is missing from the token (step 6), or you aren't in `blog-admins` (step 2). |
| "This login is for blog agents only" | The `groups` claim doesn't include the agent group, or you aren't in it (step 15). |
| "This sign-in is no longer valid" | It took longer than 10 minutes, or the page was reloaded. Start again at the login address. |
| "Okta can't be reached right now" | Check your internet connection and the issuer address in `.env`. |
| Okta's page has no **Sign up** link | The application isn't in the user profile policy, or self-service registration isn't allowed there (step 14). |
| The React app says "The form can't be shown here right now" | One of the settings for the form inside the React app is missing (step 14). The browser's console shows Okta's reason. |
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
- [Enable a sign-up form](https://developer.okta.com/docs/guides/enable-configure-signupform/main/)
- [Add a groups claim](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)
