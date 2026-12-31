# Okta setup, step by step

This guide starts with no Okta account and ends with a blog where new people can sign up, and where users, agents and administrators sign in on your own computer.

## One account, one application

You need **one Okta account**, and in it **one application** and **one authorization server**. Users, agents and administrators share them, and you manage everyone in the same Admin Console.

| In Okta | Value |
|---|---|
| Application | `GEN AI Blog` |
| Authorization server | `Blog`, with the audience `api://blog` |
| Groups | `BlogUsers`, `BlogAgents`, `BlogAdmins` |
| Scopes | `blog.agent`, `blog.admin` |

The website runs at `http://localhost:5173`, and every login has its own addresses there:

| | Users | Agents | Administrators |
|---|---|---|---|
| Button on the website | **User Login** | **Agent Login** | **Post Moderator Login** |
| Callback address | `http://localhost:5173/auth/user/callback` | `http://localhost:5173/auth/agent/callback` | `http://localhost:5173/auth/admin/callback` |
| Who may sign in | Members of `BlogUsers` or `BlogAdmins` | Members of `BlogAgents` | Members of `BlogAdmins` |
| How people get in | They sign up | You add them | You add them |
| Extra scope | None | `blog.agent` | `blog.admin` |

A scope is a permission that is written into a token. Okta gives `blog.admin` only to members of `BlogAdmins`, and `blog.agent` only to members of `BlogAgents`. The blog checks both the scope and the group, so a user's token never works for an administrator endpoint.

The callback addresses start with `BASE_URL` from `.env`. If you use the backend without the website, that is `http://localhost:8000`, so use that address in every callback.

Group names are up to you, but capital letters count. The names in Okta, in the claim (step 6) and in `.env` (step 11) must be the same.

Before you start, open http://localhost:8000/health. It should say `healthy`. If it doesn't, follow [section 1 of the setup guide](setup-guide.md#1-start-the-blog) first. The website must run as well, see its own README.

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

## Step 2: Create the three groups

1. Go to **Directory > Groups** and click **Add group**.
2. Enter the name `BlogAdmins`, exactly like this. Click **Save**.
3. Open the new group, click **Assign people**, click the assign button next to your own name, then **Done**.

Then add the groups `BlogUsers` and `BlogAgents`. They stay empty for now.

**Check:** the page of `BlogAdmins` lists you as a member.

## Step 3: Create a test user

This person is a normal blog user. You need them to prove that a normal user can't get into the administrator area.

1. Go to **Directory > People** and click **Add Person**.
2. Enter a first name, a last name and a username in the form of an email address. Use an address whose mail you can read, because Okta may send a code to it.
3. Under **Activation**, choose **Activate now**.
4. Select **I will set password** and enter a password. Clear **User must change password on first login**.
5. Click **Save**.

Open the group `BlogUsers` and assign this person. Don't add them to `BlogAdmins`.

**Check:** the person appears under **Directory > People** as active.

## Step 4: Create the application

1. Go to **Applications and Resources > Applications** and click **Create App Integration**.
2. If Okta offers a choice of experiences, choose **Classic experience**.
3. Choose **OIDC - OpenID Connect**, then **Web Application**, and click **Next**.
4. Fill in the form:

   | Field | Value |
   |---|---|
   | App integration name | `GEN AI Blog` |
   | Grant type | **Authorization Code** only. Step 10 adds a second one. |
   | Sign-in redirect URIs | Add all three callback addresses from the table at the top |
   | Sign-out redirect URIs | Remove any value. The blog doesn't use it. |
   | Assignments | **Limit access to selected groups**, then `BlogUsers`, `BlogAgents` and `BlogAdmins` |

5. Click **Save**.
6. On the **General** tab, find **Client Credentials** and click **Edit**.
7. Set **Client authentication** to **Client secret**, switch on **Proof Key for Code Exchange (PKCE)**, and click **Save**.

**Check:** the **General** tab shows a **Client ID**, a client secret and the three redirect addresses. You need the ID and the secret in step 11.

## Step 5: Create the authorization server

An authorization server creates the tokens that the blog checks.

1. Go to **Security > API**. On the **Authorization Servers** tab, click **Add Authorization Server**.
2. Enter the name `Blog` and the default audience `api://blog`. Click **Save**.

Okta lists the feature behind this, API Access Management, [as part of the free plan](https://developer.okta.com/docs/reference/org-defaults/). If you can't add a server, see [If you can't add an authorization server](#if-you-cant-add-an-authorization-server).

**Check:** the server **Blog** is in the list and is active.

## Step 6: Add the two scopes and the groups claim

### Add the scopes

1. Open the server **Blog**, go to the **Scopes** tab and click **Add Scope**.
2. Enter the name `blog.admin`, exactly like this. Enter `Manage the blog` as display phrase and description.
3. Leave the options for user consent and default scope off. If it were a default scope, tokens could contain it without asking.
4. Click **Create**.
5. Add the scope `blog.agent` in the same way, with `Work as a blog agent` as display phrase and description.

### Add the claim

The blog looks for the group inside the token of an agent or administrator. This claim puts it there.

1. On the same server, open the **Claims** tab and click **Add Claim**.
2. Fill in the form:

   | Field | Value |
   |---|---|
   | Name | `groups` |
   | Include in token type | **Access Token** |
   | Value type | **Groups** |
   | Filter | **Starts with**, then `Blog` |
   | Include in | **The following scopes**: `blog.admin` and `blog.agent` |

3. Click **Create**.

Choose **Starts with**, not **Equals**. With **Equals** and `Blog`, no group matches, and Okta leaves the claim out of the token. The administrator and agent logins then fail.

**Check:** `blog.admin` and `blog.agent` are on the **Scopes** tab, and `groups` is on the **Claims** tab.

## Step 7: Add the three access policies

These policies decide who gets which scope. Without them, Okta refuses every sign-in.

1. On the server **Blog**, go to **Access Policies** and click **Add Policy**.
2. Enter the name from the table and any description.
3. Choose **The following clients** and select **GEN AI Blog**. Click **Create Policy**.
4. Click **Add Rule**, fill in the rule, and click **Create Rule**.
5. Do the same for the other two policies:

   | Field | First policy | Second policy | Third policy |
   |---|---|---|---|
   | Policy name | `BlogAdmins` | `BlogUser` | `BlogAgents` |
   | Rule name | `Blog admin` | `Blog User` | `Blog agent` |
   | Grant type | **Authorization Code** | **Authorization Code** | **Authorization Code** |
   | User is a member of | `BlogAdmins` | `BlogUsers` and `BlogAdmins` | `BlogAgents` |
   | Scopes requested | `openid`, `profile`, `email`, `blog.admin` | `openid`, `profile`, `email` | `openid`, `profile`, `email`, `blog.agent` |
   | Access token lifetime | 1 hour | 1 hour | 1 hour |

For the user, choose **Assigned the app and a member of one of the following**. For the scopes, choose **The following scopes**, never **Any scopes**. Okta would then give `blog.admin` to everyone. The blog would still refuse them because of the missing group, but you would lose one of the two protections.

Your `Blog User` rule may also list a scope of your own, such as `blog.user`. The blog doesn't ask for it, so it makes no difference.

Someone you remove from a group keeps access until their token expires, so keep the lifetime short.

**Check:** all three policies and their rules are shown as active.

### Look at a token before you continue

1. On the same server, open the **Token Preview** tab.
2. Choose the client **GEN AI Blog**, the grant type **Authorization Code**, your own user, and the scopes `openid`, `profile`, `email` and `blog.admin`.
3. Create the preview and look at the access token.

**Check:** `groups` in the preview contains `BlogAdmins`, `aud` is `api://blog`, and `scp` contains `blog.admin`. Then choose the test user instead of yourself. Okta must refuse the preview, because the test user isn't an administrator.

## Step 8: Let new people sign up

The sign-up policy and the sign-in policy (step 9) are on **two different pages** in Okta, and both are called `GEN AI Blog` here. You need both.

1. Go to **Security > User Profile Policies** and add a policy with the name `GEN AI Blog`. Leave the existing policies as they are.
2. Open it, and on the **Enrollment** tab, edit **Profile Enrollment**.
3. Set **Self-service registration** to **Allowed**.
4. Under **Add the user to group**, choose `BlogUsers` only. Never choose `BlogAgents` or `BlogAdmins` here.
5. Keep **Email verification** on, so that people prove that the address is theirs. Click **Save**.
6. On the **Apps** tab, click **Add an App to This Policy**, click **Apply** next to **GEN AI Blog**, then **Close**.

**Check:** the policy is in the list and shows 1 app. If the app is missing there, it still uses the default policy, where sign-up is off.

The same application serves all logins, so Okta's page shows the **Sign up** link at each of them. A new person is still only in `BlogUsers`.

## Step 9: Choose how people sign in

New people can only finish the sign-up with a sign-in method that they can set up themselves. Administrators and agents need two factors.

1. Go to **Security > Authentication Policies**, open the app sign-in policies and add one with the name `GEN AI Blog`.
2. Add a rule with the name `Admins and agents`: members of `BlogAdmins` or `BlogAgents`, access allowed with **any 2 factor types**, and **Phishing resistant** switched on.
3. Edit the last rule, the **Catch-all Rule**, so that it asks for the **password** only.
4. Open the **Applications** tab of the policy, click **Add app**, choose **GEN AI Blog** and save.

Okta uses the first rule that matches, so `Admins and agents` must stay on top.

Okta warns that a password is **phishable**. That is expected for the last rule. It only applies to blog users, while administrators and agents match the stricter rule before it. If you want more protection for users too, ask for a second factor there, but then every new person must set one up.

A phishing-resistant method is, for example, a passkey, a security key or Okta FastPass. Set one up for yourself before you go on, and ask every agent to do the same. Without one, the login refuses them.

**Check:** the **Applications** tab shows **GEN AI Blog**. A policy without an app has no effect.

## Step 10: Show the sign-up form inside the website

The website's **Sign up** page shows Okta's form, the Sign-In Widget. What people type goes to Okta directly, so the blog never sees their password. The form needs the **Interaction Code** grant in three places, and Okta must trust the website. Do this in the given order, because the first part makes the option visible in the others.

1. **Switch it on:** go to **Settings > Account > Embedded widget sign-in support**, click **Edit**, tick **Interaction Code** and save.
2. **Allow it for the application:** open **GEN AI Blog**. On the **General** tab, edit **General Settings**. Under **Grant type > Advanced**, tick **Interaction Code**, keep **Authorization Code** and save.
3. **Allow it for users only:** go to **Security > API**, open the server **Blog**, then **Access Policies > BlogUser**. Edit the rule `Blog User`. Under **Grant type is > Advanced**, tick **Interaction Code** and click **Update Rule**. Don't change the rules `Blog admin` and `Blog agent`.
4. **Trust the website:** go to **Security > API > Trusted Origins** and click **Add Origin**. Enter the name `GEN AI Blog` and the origin `http://localhost:5173`, tick **CORS** only and save.

You can skip this step. The **Sign up** page then says that it can't show the form, and offers Okta's own page instead.

**Check:** after step 12, http://localhost:5173/signup shows the form.

## Step 11: Put the values in .env

Open the file `.env` in the project folder and add these lines at the end. If some of them are already there, change those instead of adding them twice.

```bash
OKTA_ISSUER=
OKTA_AUDIENCE=api://blog
OKTA_CLIENT_ID=
OKTA_CLIENT_SECRET=
OKTA_ADMIN_GROUP=BlogAdmins
OKTA_AGENT_GROUP=BlogAgents
BASE_URL=http://localhost:5173
ALLOWED_ORIGINS=["http://localhost:5173"]
```

| Value | Where to find it |
|---|---|
| `OKTA_ISSUER` | **Security > API > Blog > Settings**, field **Issuer** |
| `OKTA_CLIENT_ID`, `OKTA_CLIENT_SECRET` | Application **GEN AI Blog**, tab **General** |

An issuer looks like `https://your-org.okta.com/oauth2/aus1a2b3c4d5e6f7g8h9`. Copy it with the `/oauth2/...` part. The address without that part belongs to a different Okta server, and its tokens don't work here.

Without the two group lines, the blog expects the names `blog-admins` and `blog-agents`.

Keep the secret in `.env` only. Git ignores that file. Don't paste it into a chat or an email. The blog needs no Okta API token.

**Check:** add `/.well-known/openid-configuration` to the end of the issuer and open that address in a browser. It shows JSON, and its `issuer` value is exactly what you put in `.env`.

## Step 12: Restart the blog

In a terminal, go to the project folder and run:

```bash
docker compose up -d
docker compose exec fastapi printenv OKTA_ISSUER OKTA_CLIENT_ID
```

If you update a blog that already has accounts, make a backup first, then run the migrations as shown in the [setup guide](setup-guide.md). The agent role needs migration `0003`.

**Check:** the second command prints your issuer and your client ID. If the blog doesn't start, run `docker compose logs fastapi`. The last lines name the wrong setting.

## Step 13: Test every login

Do each test in a **new private window**, and close all private windows in between, because they share their sign-in. Keep the Admin Console in your normal window. Otherwise Okta sees two different people in one browser and stops with "Conflicting User IDs specified on state token".

### Test 1: a new person signs up

1. Open http://localhost:5173/signup and fill in the form with an email address that isn't in your Okta yet.
2. Confirm the address. If the email contains a code, type it into the form. If you use the link, copy it into the same private window, because a click may open your normal window.

**Check:** you are on the website and signed in. In Okta, the person is in `BlogUsers` and in no other blog group.

### Test 2: the new person can't become an administrator

In a new private window, click **Post Moderator Login** and sign in as the person from test 1.

**Check:** you get an error and aren't signed in.

### Test 3: an administrator signs in

In a new private window, click **Post Moderator Login** and sign in as yourself. Okta always asks for a fresh sign-in here.

**Check:** you are signed in as post moderator.

### Test 4: an agent signs in

1. In Okta, add a test person to `BlogAgents`. The sign-up never does that. The person needs a phishing-resistant method (step 9).
2. In a new private window, click **Agent Login** and sign in as that person.

**Check:** you are signed in as agent. The person from test 1 gets an error at the same login.

So far, agents may do the same as every blog user, and administrators still approve what they write. A program, such as an AI agent, can't use a sign-in page. It needs an application of its own.

Delete the test people afterwards. The free plan allows only 10 active users, so real visitors need a paid plan.

## Step 14: Call the API with a token

You only need this if you want to use the API without the website.

1. Sign in on the website as a user. Open the browser's developer tools and find **Session storage** for `http://localhost:5173`. Copy the access token from the entry `blog-session`, without the quotation marks.
2. On a Mac, save it in the terminal with this command, which reads the clipboard:

   ```bash
   USER_TOKEN=$(pbpaste)
   ```

3. Do the same as an administrator in another private window:

   ```bash
   ADMIN_TOKEN=$(pbpaste)
   ```

Ask the blog who you are:

```bash
curl http://localhost:8000/api/v1/me -H "Authorization: Bearer $USER_TOKEN"
curl http://localhost:8000/api/v1/admin/me -H "Authorization: Bearer $ADMIN_TOKEN"
```

**Check:** the answers show `"role":"user"` and `"role":"admin"`.

Now send each token to the wrong area:

```bash
curl -i http://localhost:8000/api/v1/admin/me -H "Authorization: Bearer $USER_TOKEN"
curl -i http://localhost:8000/api/v1/me -H "Authorization: Bearer $ADMIN_TOKEN"
```

**Check:** both answers start with `HTTP/1.1 401 Unauthorized`.

A token works for one hour. After that you get 401. Sign in again to get a new one. Treat a token like a password, and don't share it.

## Step 15: Retire an older setup

Skip this step if your Okta never had another application for the blog. Otherwise, wait until all four tests in step 13 pass, so that nobody is locked out.

1. **Old application:** go to **Applications and Resources > Applications**, open the old one, such as `FastAPI Blog`, and choose **Deactivate**. You can undo this. Delete the application later, when you are sure that nothing uses it.
2. Sign in on the website once more as a user and as an administrator.
3. In **Security > API > Blog > Access Policies**, remove the old application from the policies.
4. **API token:** if you created one for the blog, go to **Security > API > Tokens** and revoke it. You can't undo this, so check first that nothing else uses it.
5. In `.env`, delete the lines that the blog no longer reads: `OKTA_API_TOKEN` and `OKTA_USER_GROUP_ID`.

**Check:** all logins still work, and `.env` contains no API token.

## If something goes wrong

| What you see | What to do |
|---|---|
| "The user login isn't configured yet" or "The admin login isn't configured yet" | Fill in `OKTA_ISSUER`, `OKTA_CLIENT_ID` and `OKTA_CLIENT_SECRET` in `.env`, then run `docker compose up -d`. |
| Okta says that the `redirect_uri` is wrong | In the application, compare **Sign-in redirect URIs** with the callback addresses at the top of this guide. Every character must match. |
| "Okta didn't complete the sign-in" | Okta refused the person. Open **Reports > System Log** in Okta for the reason. At the administrator login this is correct for everyone outside `BlogAdmins`. If you are an administrator, check your membership (step 2), the scope `blog.admin` (step 6) and the rule `Blog admin` (step 7). At the user login, check the rule `Blog User`, and that the person is assigned to the application. |
| "Okta didn't accept the sign-in" | The client secret in `.env` is wrong. Copy the client ID and the secret again. |
| "The sign-in couldn't be verified" | The issuer and audience must come from the same authorization server. Also check that your computer's clock is right. |
| "This area is for blog administrators only" | The `groups` claim is missing from the token, often because its filter is **Equals** instead of **Starts with** (step 6). Or you aren't in `BlogAdmins` (step 2), or `OKTA_ADMIN_GROUP` has another spelling (step 11). |
| "This login is for blog agents only" | The `groups` claim doesn't include the agent group (step 6), you aren't in it, or `OKTA_AGENT_GROUP` has another spelling (step 11). |
| "This sign-in is no longer valid" | It took longer than 10 minutes, or the page was reloaded. Start again at the login address. |
| "Okta can't be reached right now" | Check your internet connection and the issuer address in `.env`. |
| Okta's page has no **Sign up** link | The application isn't in the sign-up policy, or self-service registration isn't allowed there (step 8). |
| The React app says "The form can't be shown here right now" | One of the settings for the form inside the React app is missing (step 10). The browser's console shows Okta's reason. "blocked by CORS policy" means that the trusted origin is missing. |
| "Conflicting User IDs specified on state token" | The browser is already signed in to Okta as someone else, usually as you in the Admin Console. Close all private windows, open a new one and start again (step 13). |
| Okta asks new people for a passkey or a second factor | The application isn't in the new sign-in policy, or the last rule there doesn't ask for the password only (step 9). |
| An agent or administrator can't finish the sign-in | They have no phishing-resistant method yet (step 9). |
| 401 with a new token | The token was copied incompletely or with its quotation marks, or it belongs to the other login. |

## If you can't add an authorization server

Use the server named `default`, which already exists.

1. Skip step 5. Open **Security > API > default** instead, and do steps 6 and 7 there.
2. On **Access Policies**, deactivate the policy that was already there. It gives every scope to everyone, `blog.admin` included.
3. In step 11, copy the issuer and the audience from the **Settings** tab of this server. The issuer ends with `/oauth2/default`, and the audience is usually `api://default`.

## When the blog gets a public address

1. Set `BASE_URL` in `.env` to the public address, such as `https://blog.example.com`, and add it to `ALLOWED_ORIGINS`.
2. In the application, add all three callbacks with that address to **Sign-in redirect URIs**, for example `https://blog.example.com/auth/user/callback`.
3. Add the address to **Trusted Origins** (step 10).
4. Run `docker compose up -d`.

## Okta's own documentation

- [Set up your org](https://developer.okta.com/docs/guides/set-up-org/main/)
- [Create OpenID Connect app integrations](https://help.okta.com/en-us/content/topics/apps/apps_app_integration_wizard_oidc.htm)
- [Create an authorization server](https://developer.okta.com/docs/guides/customize-authz-server/main/)
- [Enable a sign-up form](https://developer.okta.com/docs/guides/enable-configure-signupform/main/)
- [Embed the Sign-In Widget](https://developer.okta.com/docs/guides/embedded-siw/main/)
- [Add a groups claim](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)
