FROM nginx:1.27-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY 40-ip-reelle.sh /docker-entrypoint.d/40-ip-reelle.sh
RUN chmod +x /docker-entrypoint.d/40-ip-reelle.sh
