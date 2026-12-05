# ZoomerSpan web app (Next.js). NEXT_PUBLIC_API_URL is read by the browser, so it is baked in at build time.
FROM node:24-slim
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm install -g pnpm@12.23.0
WORKDIR /app
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN pnpm build
EXPOSE 3000
CMD ["pnpm", "start", "--hostname", "0.0.0.0", "--port", "3000"]
