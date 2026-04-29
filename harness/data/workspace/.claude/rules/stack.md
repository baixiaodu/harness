# Stack Conventions

## TypeScript (all projects)

- Strict mode — no `any`, no `@ts-ignore`, no `@ts-expect-error` without justification
- All exports typed explicitly — no inferred return types on public functions
- Files: kebab-case; Components: PascalCase; Utilities: camelCase
- Run `npm run lint && npm run format:check && npm run type-check` before "done"

## NestJS Backend

- One module per feature domain; controllers thin, logic in services
- DTOs: `class-validator` + `class-transformer`, enable `whitelist` + `forbidNonWhitelisted`
- Config: `@nestjs/config` + `ConfigService`, never `process.env` directly
- Error handling: exception filters, custom `HttpException` subclasses
- API docs: `@nestjs/swagger` decorators (`@ApiTags`, `@ApiOperation`, `@ApiResponse`)

## Next.js API Routes

- Route handlers with named exports: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`
- Validate input at boundary (Zod), return `NextResponse.json()` with status codes
- Keep handlers thin — business logic in `src/lib/`

## Prisma & Database

- Schema-first: define in `prisma/schema.prisma`, then `generate` + `migrate dev`
- One migration per logical change; descriptive names
- MySQL 8: credentials via `.env` or `prisma.config.ts`, never hardcoded in schema
- Use transactions for multi-write operations
