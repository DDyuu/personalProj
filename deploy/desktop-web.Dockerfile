# 桌面端渲染层容器化：Vite 构建静态资源，nginx 托管并反代 /api 到 erp-admin
# 基础镜像走 DaoCloud 加速源（Docker Hub 直连不稳定）
FROM docker.m.daocloud.io/library/node:20-alpine AS build
WORKDIR /app
COPY desktop/package.json desktop/package-lock.json ./
RUN npm ci --registry=https://registry.npmmirror.com \
    --fetch-retries=5 \
    --fetch-retry-mintimeout=20000 \
    --fetch-retry-maxtimeout=120000
COPY desktop/ ./
RUN npm run build:renderer

FROM docker.m.daocloud.io/library/nginx:1.27-alpine
COPY deploy/desktop-web.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
