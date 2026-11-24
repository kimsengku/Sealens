FROM node:20-alpine
WORKDIR /srv/app
COPY package.json package-lock.json* ./
RUN npm ci || npm install
COPY . .
CMD ["npm", "run", "dev"]
