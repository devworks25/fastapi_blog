# Diagrams

Each diagram is an SVG image with its Mermaid source next to it. To change one, edit the `.mmd` file and render it again:

```bash
npx -p @mermaid-js/mermaid-cli mmdc -c doc/mermaid-config.json -b white -i doc/uml/domain-class-model.mmd -o doc/uml/domain-class-model.svg
```

## Architecture

Blog users and administrators share one application and one database, and are managed in one Okta account. All logins use the same Okta application and authorization server. Each has its own sign-in address and token checks. Only administrators get the scope `blog.admin` and only agents the scope `blog.agent`, which separate the kinds of token. Agents sign in like blog users, at their own address, and so far have the same access.

![System architecture](architecture/system-architecture.svg)

## Database

![Database schema](database/database-schema.svg)

## UML models

### Services and repositories

Each endpoint calls one service. A service holds the rules and uses repositories, which hold the database queries.

![Service and repository class model](uml/service-class-model.svg)

### Domain classes

![Domain class model](uml/domain-class-model.svg)

### Login classes

![Authentication class model](uml/authentication-class-model.svg)

### Components

![Component diagram](uml/component-diagram.svg)

### Blog user login

![User login sequence](uml/user-login-sequence.svg)

### Blog user sign-up

New people fill in Okta's form inside the React app and come back signed in. Their details go from the browser to Okta directly, so the blog never sees the password. The interaction code at the end is worthless without the code verifier and the client secret, which stay in the backend.

![User sign-up sequence](uml/user-signup-sequence.svg)

### Administrator login

Three things differ from the user login: Okta always asks for a fresh sign-in, the `blog.admin` scope and the `blog-admins` group are required, and the returned token only works for `/api/v1/admin`.

![Administrator login sequence](uml/admin-login-sequence.svg)

## Flows

### Who may do what

![Request authorization flow](flows/request-authorization-flow.svg)

### Writing and publishing

![Publishing flow](flows/publishing-flow.svg)

### Commenting

![Comment flow](flows/comment-flow.svg)
