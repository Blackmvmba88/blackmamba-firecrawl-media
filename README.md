# BlackMamba Media

Aplicación local para pegar un enlace público, descargar el audio o video automáticamente y reproducirlo en la misma pantalla.

## Arranque

Se necesita Python 3.10 o posterior, Node.js con npm y la sesión de Firecrawl. Para comprobar la sesión o iniciar una nueva:

```sh
npx --yes firecrawl-cli@1.24.4 --status
npx --yes firecrawl-cli@1.24.4 login --browser
```

```sh
uv run --no-project --with-requirements requirements.txt python app.py
```

Abre [BlackMamba Media](http://127.0.0.1:8765) y pega un enlace. Los archivos se guardan en `~/Downloads/BlackMamba Media`. Puedes cambiar el destino mediante `MEDIA_DOWNLOAD_DIR` y el puerto mediante `MEDIA_PORT`.

Firecrawl inspecciona las páginas en busca de direcciones públicas de audio o video. Si pegas la URL directa de un archivo, la app lo descarga por HTTP. El reproductor usa los formatos compatibles con tu navegador. El flujo admite archivos de hasta 1 GB. Las páginas que solo exponen un reproductor con URL `blob:`, transmisión segmentada o contenido protegido quedan fuera del alcance actual.
