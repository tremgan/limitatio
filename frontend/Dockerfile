# The client image. Static files behind nginx, no Python and no database
# credential: everything it knows it asks the API for.
#
# Built from this directory:
#   docker build --platform linux/amd64 -f frontend/Dockerfile \
#     --build-arg VITE_API_BASE=https://api.limitatio.ch frontend
FROM node:22-alpine AS web
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Baked at build time, because Vite substitutes `import.meta.env` into the
# bundle. A different API means a different image, which is the honest reading:
# the page cannot be repointed without rebuilding it.
ARG VITE_API_BASE=""
ENV VITE_API_BASE=$VITE_API_BASE
RUN npm run build

FROM nginx:alpine
COPY --from=web /app/dist /usr/share/nginx/html
# `/demo` is the same document as `/`: the client reads `location.pathname` and
# picks the form or the worked examples. FastAPI answered both routes with the
# same bytes; nginx has to be told, or `/demo` is a 404 on reload.
# Port 8000, not nginx's conventional 8080: the container app's ingress
# `targetPort` is 8000 and that setting lives in Azure rather than in this
# repository, so the reviewable half is the one that moves. Revision 0000008
# sat in `Activating` forever because nothing answered on 8000, and Azure kept
# serving the previous revision -- a deploy that changed nothing and said so
# only in the verify step.
RUN printf 'server {\n\
  listen 8000;\n\
  root /usr/share/nginx/html;\n\
  location /assets/ { expires 1y; add_header Cache-Control "public, immutable"; }\n\
  location / { try_files $uri /index.html; }\n\
}\n' > /etc/nginx/conf.d/default.conf

EXPOSE 8000
