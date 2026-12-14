# Archivos de terceros

Se copian aquí para no depender de un CDN (B3). No se editan a mano.

| Archivo | Paquete y versión | Fuente oficial | SHA-256 del archivo |
|---|---|---|---|
| htmx.min.js | htmx.org 2.0.11 (licencia 0BSD) | https://registry.npmjs.org/htmx.org/-/htmx.org-2.0.11.tgz (`package/dist/htmx.min.js`) | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| pico.min.css | @picocss/pico 2.1.1 (licencia MIT) | https://registry.npmjs.org/@picocss/pico/-/pico-2.1.1.tgz (`package/css/pico.min.css`) | `fbc9a63fc9fc9f72d12fd7fc9806e11fa9f77ae4f9cad146b27003a1119ba3db` |

Integridad de los paquetes publicada por npm (coincide con la descarga):

- htmx.org 2.0.11: `sha512-Thx/WtpeOQqSrqBCw/A1cwGJGg4UrVa3+sW0GmrM3p4gJgO89ecH4qtbnyzDDWFvBTqjnIMCgELTNt636dtamA==`
- @picocss/pico 2.1.1: `sha512-kIDugA7Ps4U+2BHxiNHmvgPIQDWPDU4IeU6TNRdvXQM1uZX+FibqDQT2xUOnnO2yq/LUHcwnGlu1hvf4KfXnMg==`

Para verificar el hash en tu equipo:

PowerShell: `Get-FileHash app\static\vendor\htmx.min.js -Algorithm SHA256`

bash: `sha256sum app/static/vendor/htmx.min.js`
