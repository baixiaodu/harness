---
paths:
  - "projects/*/backend/src/**/*.ts"
  - "projects/*/backend/nest-cli.json"
  - "projects/*/backend/tsconfig.json"
---

# NestJS Best Practices

## Module Structure

- One module per feature domain (e.g., `UsersModule`, `PostsModule`)
- Keep controllers thin — business logic belongs in services
- Use `@nestjs/common` decorators for validation and documentation

## Dependency Injection

- Use constructor injection for all dependencies
- Mark injectable services with `@Injectable()` decorator
- Use factory providers for dynamic dependencies

## Configuration

- Use `@nestjs/config` for environment variables
- Validate config with schema in `ConfigModule.forRoot`
- Never access `process.env` directly — inject `ConfigService`

## Error Handling

- Use exception filters for global error handling
- Create custom exceptions extending `HttpException`
- Log errors with context (module, method, user ID)

## API Documentation

- Use `@nestjs/swagger` for all endpoints
- Add `@ApiTags`, `@ApiOperation`, `@ApiResponse` decorators
- Access docs at `http://localhost:3000/docs`
