---
name: changing-database-tables
description: Explains how to change the PostgreSQL tables of the blog safely with SQLAlchemy models and Alembic migrations in genai_blog. Use when adding, changing or removing a table or column, or when a migration has to be written, run or undone.
---

# Change a database table

1. Change the table in `app/models/`.
2. Create the migration, with the containers running:

   ```bash
   docker compose exec fastapi alembic revision --autogenerate -m "what changed"
   ```

3. Read the new file in `migrations/versions/`. Its functions need docstrings too, and a renamed column looks like one deleted and one added, which would lose the data.
4. Update `doc/database/database-schema.mmd`, and render it as the [diagram guide](../../../doc/README.md) shows.
5. Run the tests. One fails when models and migrations differ.
6. **[Back up the database](../../../doc/setup-guide.md#upgrade-a-blog-with-existing-posts) first**, then upgrade it:

   ```bash
   docker compose exec fastapi alembic upgrade head
   ```

Migrations never run by themselves. Never delete `data-sync/`: it holds the real posts.
