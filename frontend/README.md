# Frontend (Container A)

Servidor web Nginx (`nginx:alpine`) para servir la interfaz de usuario de **Signalflow**.

## Archivos incluidos
* `Signalflow.html`: Interfaz de usuario interactiva.
* `nginx.conf`: Configuración personalizable para Nginx.
* `Dockerfile`: Especificación del contenedor de producción.
* `docker-compose.yml`: Configuración para levantar el servicio localmente.

## Instrucciones de ejecución
```bash
docker compose up -d

