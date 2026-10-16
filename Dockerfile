FROM nginx:alpine

# Elimina la página por defecto de Nginx
RUN rm -rf /usr/share/nginx/html/*

# Copia tu archivo HTML a la carpeta de Nginx
COPY . /usr/share/nginx/html/

# Lo renombra a index.html para que cargue automáticamente
RUN cp "/usr/share/nginx/html/Signalflow.html" /usr/share/nginx/html/index.html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]