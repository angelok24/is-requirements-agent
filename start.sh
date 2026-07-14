#!/bin/bash

if [ -f .env ]; then
    export $(grep -v '^#' .env | xargs)
fi

# 1. Qdrant
if docker ps --filter "name=qdrant" --filter "status=running" -q | grep -q .; then
    echo "✓ Qdrant уже запущен"
else
    docker start qdrant 2>/dev/null || \
        docker run -d --name qdrant -p 6333:6333 \
            -v "$(pwd)/qdrant_storage:/qdrant/storage" qdrant/qdrant
    if [ $? -ne 0 ]; then
        echo "✗ Не удалось запустить Qdrant"
        exit 1
    fi
    echo "✓ Qdrant запущен"
fi

# 2. Frontend
if [ ! -f web/static/index.html ]; then
    echo "⚠ Фронтенд не собран. Запускаю сборку..."
    if [ ! -d web/frontend/node_modules ]; then
        (cd web/frontend && npm install)
        if [ $? -ne 0 ]; then
            echo "✗ npm install не удался"
            exit 1
        fi
    fi
    (cd web/frontend && ./node_modules/.bin/vite build)
    if [ $? -ne 0 ]; then
        echo "✗ Сборка фронтенда не удалась"
        exit 1
    fi
    echo "✓ Фронтенд собран"
fi

# 3. Web
mkdir -p logs
PID=$(lsof -ti:8000 2>/dev/null)
if [ -n "$PID" ]; then
    if ps -p "$PID" -o comm= 2>/dev/null | grep -q "uvicorn\|python"; then
        kill "$PID"
        echo "↺ Старый веб-сервер остановлен (PID $PID)"
    else
        echo "✗ Порт 8000 занят другим процессом (PID $PID)"
        exit 1
    fi
fi
nohup uvicorn web.app:app --host 0.0.0.0 --port 8000 > logs/web.log 2>&1 &
echo "✓ Веб-сервер запущен (PID $!, логи: logs/web.log)"
