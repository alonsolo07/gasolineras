# Gasolineras baratas (PWA)

Mapa de gasolineras con precios del Ministerio, lista de las más baratas a la vista
y recomendación por ruta. Se instala en el móvil como una app.

## Probarlo en tu PC

```
python etl/descargar.py            # crea web/data/gasolineras.json y db/historico.sqlite
cd web
python -m http.server 8000         # abre http://localhost:8000
```

## Publicarlo para usarlo en el móvil (GitHub Pages, gratis)

1. Crea un repositorio **público** en GitHub y sube esta carpeta entera
   (rama `main`, con `.github/` incluida).
2. En el repositorio: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
3. Pestaña **Actions → "Actualizar precios y publicar" → Run workflow**.
   Tarda 1–2 minutos. Al terminar, la URL aparece en el job:
   `https://TU_USUARIO.github.io/NOMBRE_REPO/`
4. Abre esa URL en el móvil:
   - **Android (Chrome):** menú ⋮ → *Instalar aplicación* / *Añadir a pantalla de inicio*.
   - **iPhone (Safari):** botón Compartir → *Añadir a pantalla de inicio*.

Desde ahí, los precios se actualizan solos cada hora (el flujo descarga y republica).

## Si algo falla

- **El flujo falla en "Descargar precios":** el Ministerio puede rechazar las IPs de GitHub
  o dar error de certificado. Mira el mensaje en Actions. Alternativa: ejecuta
  `python etl/descargar.py --solo-json` en un ordenador tuyo cada hora y sube el JSON.
- **Los datos dejan de actualizarse tras semanas:** GitHub desactiva los flujos
  programados de repositorios públicos sin actividad durante 60 días. Entra en Actions
  y vuelve a activarlo (o haz cualquier commit).
- **La web instalada muestra una versión vieja:** ciérrala del todo y ábrela de nuevo;
  el service worker se actualiza en la segunda carga.

## Notas de uso

- El mapa base, las rutas y el buscador usan servicios gratuitos de OpenStreetMap
  (uso ligero/personal). Si la compartes con mucha gente, cambia a un proveedor con cuenta.
- Datos: Ministerio para la Transición Ecológica y el Reto Demográfico (Geoportal de Gasolineras).
