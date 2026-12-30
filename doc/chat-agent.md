# Chat agent

The chat window of the website talks to an AI agent. It can find and read posts, write a new post, comment on a published post, and delete the person's own posts. It can't change a post or approve anything.

## How it works

```mermaid
flowchart LR
    W[Chat window] -->|message or decision| A[Chat agent, /api/v1/chat-agent]
    A -->|conversation| O[OpenAI]
    A -->|the person's token| G[MCP gateway, /me/mcp]
    G -->|the person's token| B[Blog API]
```

The agent never uses the posts or comments of this project directly. Everything goes through the MCP gateway in `fast_api_blog_mcp`, and only the gateway calls the blog API.

1. The person writes a message. The AI reads what it needs with the gateway's reading tools.
2. When the AI wants to change something, the agent stops and returns a `proposal`. The website shows the complete change with two buttons.
3. Only an approval runs the tool. The `outcome` in the answer says what really happened. It comes from the program, not from the AI.

## Safety

- **Own posts only.** The gateway and the API get the person's own token. The API answers "This post doesn't exist." for a post that someone else wrote.
- **No change without a click.** A post or comment can contain text that gives the AI orders. It could still influence an answer, but it can't create, comment or delete.
- **The title is looked up.** Before a deletion, the agent reads the title through the gateway instead of trusting the AI.
- **Conversations are private** to each account and expire after 30 minutes without a message. OpenAI receives the messages and every post that the agent reads, drafts included.
- **Limited cost.** One message leads to at most 8 calls of the AI model.

## Set it up

1. Start the gateway in `fast_api_blog_mcp` with `docker compose up -d --build`. It needs the Okta values in its `.env`.
2. Set `OPENAI_API_KEY` in this project's `.env`, then run `docker compose up -d --build`.

| Setting | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | empty | Without it, the chat says that it isn't set up. |
| `OPENAI_CHAT_MODEL` | gpt-4o-mini | The AI model. It must support tools. |
| `MCP_GATEWAY_URL` | http://host.docker.internal:8100/me/mcp in Docker | The gateway's address for signed-in people |

If the chat says that it is unavailable and the log shows "Incorrect API key", your terminal may have an old `OPENAI_API_KEY`, for example from `~/.zshrc`. Docker Compose prefers that one to `.env`. Remove the old key there, open a new terminal, and run `docker compose up -d` again. To ignore it once:

```bash
env -u OPENAI_API_KEY docker compose up -d
```

## Endpoints

Both need the token of a blog user or agent.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/chat-agent/messages` | Send `text`, and the returned `session_id` again for follow-ups |
| `POST /api/v1/chat-agent/decision` | Approve or cancel: `session_id`, `proposal_id` and `is_approved` |

The [chat assistant](chat-assistant.md) is something else: it answers questions from FAQ documents and is off by default.
