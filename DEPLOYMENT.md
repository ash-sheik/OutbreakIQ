# OutbreakIQ Deployment Guide

## Quick Start (Docker)

```bash
# 1. Copy environment template
cp .env.example .env
# Edit .env with your credentials

# 2. Build and start services
docker-compose up -d

# 3. Apply database migrations
docker-compose exec api python scripts/apply_migration.py

# 4. Verify health checks
curl http://localhost:8000/health
curl http://localhost:8501
```

## Services

| Service | Port | Description |
|---------|------|-------------|
| API | 8000 | FastAPI backend |
| MySQL | 3306 | Database |
| Dashboard | 8501 | Streamlit UI |

## Production Deployment Options

### Option 1: Render

1. Connect your GitHub repository
2. Add environment variables from `.env`
3. Set Dockerfile path: `Dockerfile`
4. Add MySQL as a managed database add-on

### Option 2: Railway

1. Import GitHub repository
2. Add PostgreSQL/MySQL plugin
3. Configure environment variables
4. Deploy

### Option 3: AWS ECS

1. Build and push Docker image
2. Create ECS task definition
3. Set up RDS MySQL instance
4. Configure load balancer

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DB_HOST` | Yes | - | MySQL host |
| `DB_PORT` | No | 3306 | MySQL port |
| `DB_USER` | Yes | - | MySQL username |
| `DB_PASSWORD` | Yes | - | MySQL password |
| `DB_NAME` | Yes | - | Database name |
| `GROQ_API_KEY` | Yes | - | Groq API key |
| `GROQ_MODEL` | No | openai/gpt-oss-120b | AI model |

## Health Checks

The application provides health endpoints:

- **API Health**: `http://localhost:8000/health`
- Returns database connectivity status
- Used by Docker health checks

## Logs

```bash
# View API logs
docker-compose logs -f api

# View MySQL logs
docker-compose logs -f mysql

# View dashboard logs
docker-compose logs -f dashboard
```

## Backups

```bash
# MySQL database backup
docker-compose exec mysql mysqldump -u root -p${MYSQL_ROOT_PASSWORD} ${DB_NAME} > backup.sql

# Restore
docker-compose exec mysql mysql -u root -p${MYSQL_ROOT_PASSWORD} ${DB_NAME} < backup.sql
```

## Security Notes

- Never commit `.env` files to version control
- Use strong passwords for MySQL root user
- Restrict API access in production environments
- Consider adding authentication middleware