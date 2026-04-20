---
paths:
  - "projects/*/backend/src/**/*.ts"
  - "projects/*/backend/nest-cli.json"
  - "projects/*/backend/tsconfig.json"
---

# NestJS Backend Standards

## TypeScript

- Strict mode enabled — no `any`, no `@ts-ignore`
- All exports must be typed explicitly
- Use interface for DTOs, type for complex unions
- Enable decorator metadata for dependency injection

## Project Structure

```
src/
  common/           # Shared utilities, decorators, filters
  config/           # Configuration modules
  modules/          # Feature modules
    users/
      users.controller.ts
      users.service.ts
      users.module.ts
      dto/
      entities/
  main.ts
```

## Module Pattern

- One module per feature domain
- Controllers handle HTTP layer only
- Services contain business logic
- Use `@nestjs/swagger` decorators for API docs

## DTOs & Validation

- Use `class-validator` decorators for all DTOs
- Use `class-transformer` for type conversion
- Enable `whitelist` and `forbidNonWhitelisted` in validation pipe

```typescript
import { IsEmail, IsNotEmpty, IsOptional, IsString } from 'class-validator';

export class CreateUserDto {
  @IsEmail()
  @IsNotEmpty()
  email: string;

  @IsString()
  @IsOptional()
  name?: string;
}
```

## Database (Prisma)

- Use Prisma for all database access
- One migration per logical change
- Use transactions for multi-write operations
- Define relations explicitly in schema

## Error Handling

- Use NestJS filters for global error handling
- Return consistent error response format
- Log errors with context

## Testing

- Unit tests with Jest for services
- E2E tests with Supertest for controllers
- Test happy path + edge cases
