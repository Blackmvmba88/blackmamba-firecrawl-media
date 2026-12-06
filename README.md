# BlackMamba Media

Aplicación local para pegar un enlace público, descargar el audio o video automáticamente y reproducirlo en la misma pantalla.

## Arranque

Se necesita Python 3.10 o posterior, Node.js con npm y la sesión de Firecrawl. La descarga desde YouTube también requiere `yt-dlp` y FFmpeg. Para comprobar la sesión o iniciar una nueva:

```sh
npx --yes firecrawl-cli@1.24.4 --status
npx --yes firecrawl-cli@1.24.4 login --browser
```

```sh
uv run --no-project --with-requirements requirements.txt python app.py
```

Abre [BlackMamba Media](http://127.0.0.1:8765) y pega un enlace. Los archivos se guardan en `~/Downloads/BlackMamba Media`. Puedes cambiar el destino mediante `MEDIA_DOWNLOAD_DIR` y el puerto mediante `MEDIA_PORT`.

Firecrawl inspecciona las páginas en busca de direcciones públicas de audio o video. Si pegas la URL directa de un archivo, la app lo descarga por HTTP. El reproductor usa los formatos compatibles con tu navegador. El flujo admite archivos de hasta 1 GB. Si Firecrawl no encuentra un archivo directo de YouTube, la app usa yt-dlp automáticamente. Primero intenta un MP4 con H.264 y, si no logra descargarlo, intenta guardar el audio en MP3.

## Dividir un archivo

Mueve la perilla hacia arriba o abajo, o usa las flechas del teclado, para elegir de 2 a 24 partes de igual duración. Pulsa **Dividir** para que FFmpeg genere los clips. Puedes reproducirlos en la tarjeta y guardar cada parte. Los cortes quedan en una subcarpeta de la carpeta de descargas.

Los cortes se organizan en `Cortes` y se reutilizan al elegir de nuevo la misma cantidad para el mismo archivo. **Preparar lote para Suno** guarda MP3 numerados, abre la carpeta y busca una pestaña de Suno Studio en Safari. La preparación es local. La carga al proyecto de Suno se realiza en Studio.

En macOS, **Enviar lote a Suno Studio** pasa los cortes originales en orden numérico a la pestaña de Safari. Cuando aparezca la barra de BlackMamba Media en Suno, haz un clic en el punto de inicio de la línea de tiempo. Suno recibe el lote mediante su área de importación. Revisa el resultado en el proyecto antes de volver a enviar el mismo lote. Safari requiere **Permitir JavaScript en Eventos Apple** en sus ajustes de **Desarrollador**. El envío admite hasta 100 MiB por lote.
