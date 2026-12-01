FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173

# Dev server for now; a production build/serve stage lands with Phase 1 polish.
CMD ["npm", "run", "dev", "--", "--host"]
