import "ol/ol.css";
import "@giscience/ol-print-layout-control/dist/ol-print-layout-control.css";
import "ol-geocoder/dist/ol-geocoder.css";
import "./geocoder.css";
import "../shared/bottom-sheet.css";
import "../shared/map-page-layout.css";
import "./create.css";
import "filebokz/dist/filebokz.css";
import "filebokz/dist/filebokz-theme.css";
import "./filebokz.css";

import {
    addGeocoderControl,
    addLayerSwitcherControl,
    addPrintLayoutControl,
    createMap,
} from "../shared/map/map.js";
import { bindFormToLayerSwitcherControl, bindFormToPrintLayoutControl } from "./form";
import { MessageController } from "./messageController";
import {
    getSanitizedUrlSearchParams,
    hasFeatureFlagParam,
    initBottomSheets,
    setUrlSearchParams
} from "../shared";
import { addOAMLayer, addUserLayerControl, getOAMItemId, isOAMLayer } from "../shared/map/oamLayer";
import filebokz from "filebokz";


/**
 * This is the main script which is invoked after DOM Content of create.html is loaded.
 */

// get all relevant params in case a permalink has been used to set the application state
const {
    center, zoom, layer, orientation, format,
} = getSanitizedUrlSearchParams();

// invalid params will be replaced by sanitized ones
setUrlSearchParams({
    center, zoom, layer, orientation, format,
});

if (hasFeatureFlagParam("userlogo")) {
    // initialize the drag and drop enabled file-uploader
    filebokz();
    // the remove button is gone after a file was removed -> return focus to the file input
    document.querySelector(".filebokz")?.addEventListener("file-removed", (e) => {
        e.currentTarget.querySelector("input[type=file]")?.focus();
    });
    // make the option visible
    document.querySelector("details#userlogo").toggleAttribute("hidden");
}

// page setup bottom sheet on mobile
initBottomSheets();

const map = await createMap("map", center, zoom, layer);
const printLayoutControl = addPrintLayoutControl(map, format, orientation);
const messageController = new MessageController();

bindFormToPrintLayoutControl(printLayoutControl, messageController);
addGeocoderControl(map);

const layerSwitcher = addLayerSwitcherControl(map);
const userLayerControl = addUserLayerControl(map, layerSwitcher);

bindFormToLayerSwitcherControl(layerSwitcher, userLayerControl);
// add additional layers
if (isOAMLayer(layer)) {
    await addOAMLayer(getOAMItemId(layer), map, layerSwitcher);
} else {
    // set initial form value from ol-control
    document.getElementById("layer").value = layerSwitcher.get("activeLayer").get("name");
}
