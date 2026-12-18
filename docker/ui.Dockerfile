# syntax=docker/dockerfile:1
# HeatShift dashboard as static files behind nginx.
# Build from the repository root:
#   docker build -f docker/ui.Dockerfile -t heatshift-ui .
# By default the image serves the committed static data (ui/public/data, D66): no API needed.
# To call a live API instead, add --build-arg VITE_API_URL=https://<api-host>.
# Base images are pinned by digest; update the tag and digest together.

FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY ui/ ./
ARG VITE_API_URL=""
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

FROM nginx:1.30-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
# The nginx image renders templates with envsubst at start-up, so PORT can be set by the host
# (Cloud Run sets it; 8080 otherwise).
ENV PORT=8080
COPY docker/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /ui/dist /usr/share/nginx/html
EXPOSE 8080
