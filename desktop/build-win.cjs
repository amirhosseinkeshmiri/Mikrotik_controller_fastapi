"use strict";
// NSIS ships Farsi.nlf. electron-builder 26 maps fa to the ISO English name Persian.
const { langIdToName } = require("app-builder-lib/out/util/langs");
langIdToName.fa = "Farsi";
const { build, Platform, Arch } = require("electron-builder");
build({ targets: Platform.WINDOWS.createTarget("nsis", Arch.x64), publish: "never" })
  .catch(error => {console.error(error);process.exitCode = 1;});
