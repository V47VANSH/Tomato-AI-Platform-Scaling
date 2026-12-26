# The console:  docker build portal

# Stage 1 installs exactly the packages in package-lock.json, and builds the console.
FROM node:22.24.0-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Stage 2 is what runs: one folder with the server and only the libraries it needs.
FROM node:22.24.0-bookworm-slim
# The finished console is started by Node alone. The programs that install packages only bring known holes with them.
RUN rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /opt/yarn* /usr/local/bin/yarn*
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
# Not root. If somebody breaks into the console, they are a user without rights.
USER 10001:10001
CMD ["node", "server.js"]
