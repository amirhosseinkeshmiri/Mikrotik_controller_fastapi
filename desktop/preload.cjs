"use strict";

const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("desktopRouters", {
  list: () => ipcRenderer.invoke("desktop:router-vault", "list"),
  load: (index) => ipcRenderer.invoke("desktop:router-vault", "load", index),
  save: (profile) => ipcRenderer.invoke("desktop:router-vault", "save", profile),
});
