const ATTRIBUTION = "Weather data by Open-Meteo.com · Place data © OpenStreetMap contributors · " +
  "Map by OpenFreeMap © OpenMapTiles · Road routes by OSRM · " +
  "Sights and local tips from Wikipedia and Wikivoyage (CC BY-SA) · Photos from Wikimedia (each links to its licence) · Emergency number sources are shown with each result.";

export default function Footer({ health }) {
  return (
    <footer id="foot">
      Prices are synthetic <b>estimates</b> unless marked <b>live</b>. Saving a trip books nothing and takes no
      payment.<br />
      <span id="attr">{ATTRIBUTION}{health ? ` Mode: ${health.mode} · engine: ${health.engine}` : ""}</span>
    </footer>
  );
}
