import { getUUIDFromURL, poll, handleMainMessage, getUUIDFromSearchParam } from "../shared";

const pdfMapResultUrl = `/api/status/${getUUIDFromSearchParam("pdf-map")}/pdf-map-result`;
const vectorResultsUrl = `/api/status/${getUUIDFromURL()}/vector-results`;
const rasterResultsUrl = `/api/status/${getUUIDFromURL()}/raster-results`;

await Promise.all([
    poll(pdfMapResultUrl, "pdf-map"),
    poll(vectorResultsUrl, "vector-data"),
    poll(rasterResultsUrl, "raster-data"),
])
    .then(handleMainMessage)
    .then((results) => {
        const vectorResults = results[1].jsonBody;
        const baseUrl = location.origin;
        const vectorDownloadUrl = encodeURIComponent(`${baseUrl}${vectorResults.href}`);
        const geoJsonIoHref = `https://geojson.io/#data=data:text/x-url,${vectorDownloadUrl}`;
        document.getElementById("geojsonio-link").setAttribute("href", geoJsonIoHref);
        const uMapHref = `https://umap.openstreetmap.fr/en/map/?dataUrl=${vectorDownloadUrl}`;
        document.getElementById("umap-link").setAttribute("href", uMapHref);
    });
