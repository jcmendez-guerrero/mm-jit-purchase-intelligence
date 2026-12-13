# syntax=docker/dockerfile:1
FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS build
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
COPY apps/web/nginx-main.conf /etc/nginx/nginx.conf
COPY apps/web/nginx.conf.template /etc/nginx/templates/default.conf.template
ENV API_BFF_URL=http://api-bff:8000 API_BFF_HOST=api-bff:8000
COPY --from=build /app/dist /usr/share/nginx/html
# Non-root nginx needs writable cache/pid paths.
RUN touch /tmp/nginx.pid \
 && chown -R 101:101 /tmp/nginx.pid /var/cache/nginx /var/run /var/log/nginx /etc/nginx/conf.d /usr/share/nginx/html
USER 101
EXPOSE 8080
