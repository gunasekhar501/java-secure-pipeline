FROM nginx:1.25-alpine

RUN rm /etc/nginx/conf.d/default.conf

COPY nginx/dashboard.conf /etc/nginx/conf.d/default.conf

COPY dashboard/index.html        /usr/share/nginx/html/index.html
COPY dashboard/app.html          /usr/share/nginx/html/app.html
COPY dashboard/sample.html       /usr/share/nginx/html/sample.html
COPY dashboard/ppt-preview.html  /usr/share/nginx/html/ppt-preview.html

EXPOSE 80
