---
name: changing-database-tables
description: Changes the PostgreSQL tables of the blog in genai_blog with SQLAlchemy models and Alembic migrations, with a backup first. Use when the user asks to add, rename or remove a table or column, to save a new kind of data, or to write, run or undo a migration.
---

# Change a database table

Real posts are at stake, so keep this order. Copy the checklist and tick off each step:

```text
- [ ] 1. Model changed
- [ ] 2. Migration created and read
- [ ] 3. Diagram updated
- [ ] 4. Tests pass
- [ ] 5. Backup made and not empty
- [ ] 6. Tables upgraded and health checked
```

1. Change the table in the `models.py` of its subject, such as `app/post/models.py`. A new `models.py` also needs an import in `migrations/env.py`, or Alembic doesn't see its tables.
2. With the containers running, create the migration:

   ```bash
   docker compose exec fastapi alembic revision --autogenerate -m "what changed"
   ```

   Then read the new file in `migrations/versions/`. A renamed column looks like one deleted and one added, which would lose its data: change it to `op.alter_column`. The functions need docstrings, too.
3. Update `doc/database/database-schema.mmd`, and render it as the [diagram guide](../../../doc/README.md) shows.
4. Run `docker compose run --rm --build tests`. If a test fails, fix the model or the migration and run it again. Go on only when all pass.
5. Back up the database outside the project folder, and check that the file isn't empty:

   ```bash
   docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "../blog-backup-$(date +%Y%m%d-%H%M).dump"
   ```

6. Upgrade the tables. http://localhost:8000/health must then say `healthy`:

   ```bash
   docker compose exec fastapi alembic upgrade head
   ```

If something went wrong, read [how to return to the backup](../../../doc/setup-guide.md#upgrade-a-blog-with-existing-posts) before you try anything else. Never delete `data-sync/`: it holds the real posts.
