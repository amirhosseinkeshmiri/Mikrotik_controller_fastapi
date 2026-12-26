"use strict";

const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("desktopDatabase", {
  run: (action, value) => ipcRenderer.invoke("desktop:database", action, value),
});
contextBridge.exposeInMainWorld("desktopRouters", {
  list: () => ipcRenderer.invoke("desktop:router-vault", "list"),
  load: (index) => ipcRenderer.invoke("desktop:router-vault", "load", index),
  save: (profile) => ipcRenderer.invoke("desktop:router-vault", "save", profile),
});

contextBridge.exposeInMainWorld("desktopNetwork", {
  run: (action, value) => ipcRenderer.invoke("desktop:network", action, value),
});
