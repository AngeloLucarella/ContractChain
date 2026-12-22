
# Stage 1: build React/Vite
FROM node:24-alpine AS builder

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./

RUN npm ci

COPY frontend/ ./

ARG VITE_API_BASE_URL=http://127.0.0.1:8000
ARG VITE_RPC_URL=http://127.0.0.1:8545
ARG VITE_GOVERNANCE_ADDRESS=

ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_RPC_URL=${VITE_RPC_URL}
ENV VITE_GOVERNANCE_ADDRESS=${VITE_GOVERNANCE_ADDRESS}

RUN npm run build

# Stage 2: static web server
FROM nginx:1.28-alpine

COPY --from=builder /app/dist/ /usr/share/nginx/html/

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
