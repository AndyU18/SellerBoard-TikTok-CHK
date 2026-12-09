# Imagen del frontend: compila con Vite y sirve el resultado con nginx (que también reenvía /api al backend).
# Construir desde frontend/:
#   docker build -t chk-frontend --build-arg VITE_SUPABASE_URL=... --build-arg VITE_SUPABASE_PUBLISHABLE_KEY=... .
# Las dos variables VITE_ son públicas (van dentro del JavaScript que descarga el navegador). NUNCA pases aquí
# la clave secreta de Supabase.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_PUBLISHABLE_KEY=$VITE_SUPABASE_PUBLISHABLE_KEY
RUN npm run build

FROM nginx:1.27-alpine
# Plantilla de nginx: la imagen oficial la procesa al arrancar (envsubst) y genera /etc/nginx/conf.d/default.conf.
# Valores por defecto = docker compose. Railway inyecta su propio PORT y se redefinen BACKEND_URL y NGINX_RESOLVER
# (ver docs/DESPLIEGUE_RAILWAY.md).
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
ENV PORT=80 \
    BACKEND_URL=http://backend:8000 \
    NGINX_RESOLVER=127.0.0.11
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s CMD wget -qO- http://127.0.0.1:${PORT}/ >/dev/null || exit 1
