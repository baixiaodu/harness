# NestJS + Vue3 + MySQL Stack

## Quick Start

```bash
# Install dependencies
cd backend && npm install
cd ../frontend && npm install

# Start MySQL
docker compose up -d mysql

# Run migrations
cd backend && npx prisma migrate dev

# Start backend
cd backend && npm run start:dev

# Start frontend (new terminal)
cd frontend && npm run dev
```

## Services

| Service | URL |
|---------|-----|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:3000 |
| Swagger Docs | http://localhost:3000/docs |

## Docker

```bash
# Start all services
docker compose up -d

# View logs
docker compose logs -f

# Stop all services
docker compose down

# Reset database
docker compose down -v
```
