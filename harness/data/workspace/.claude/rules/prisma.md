---
paths:
  - "projects/*/backend/prisma/**/*"
  - "projects/*/backend/prisma.config.ts"
---

# Prisma & Database

- Schema-first: define models in `prisma/schema.prisma`, then generate + migrate
- MySQL 8: `url` is in `.env` or `prisma.config.ts`, NOT hardcoded in schema
- After schema changes: `npx prisma generate` then `npx prisma migrate dev --name <descriptive-name>`
- Migration names should be descriptive: `create-users-table`, `add-email-index`
- Database: MySQL 8 on `mysql:3306`, credentials `root/sandbox/sandbox` (database: nestjs_vue)
- Direct access: `mysql -u root -psandbox -h 127.0.0.1`
- Browse data: `npx prisma studio` (port 5555)
