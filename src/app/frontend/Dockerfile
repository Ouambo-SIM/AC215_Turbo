# Turbo frontend: nginx serves the dashboard and forwards /api/ to the Turbo API.
FROM nginx:alpine

# nginx's image fills ${API_UPSTREAM} into this template when the container starts
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY index.html /usr/share/nginx/html/index.html
COPY css/ /usr/share/nginx/html/css/
COPY js/ /usr/share/nginx/html/js/

# Where the API lives. Docker Compose: the service name. Cloud Run: the API's https URL.
ENV API_UPSTREAM=http://turbo-api:8080

EXPOSE 80
