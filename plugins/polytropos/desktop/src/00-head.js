/* Polytropos in Hermes Desktop: the live route above the input, a page, a status bar item, a settings page, palette
   commands and marks in the model menu and the chat list, on the same /api/plugins/polytropos routes as the web
   dashboard's tab, through ctx.rest. Plain React through Hermes's plugin
   SDK, no JSX. scripts/build_desktop.py joins these files in name order into ../plugin.js and writes its imports and
   its export, so no file here imports or exports anything. All text is set as text, never as HTML. */

const React = HermesReact;
const SDK = HermesSDK;  // a namespace: an export this Desktop lacks is undefined instead of failing the whole load
const h = React.createElement;
const { useState, useEffect, useRef, useMemo, useCallback, useLayoutEffect } = React;
const ID = "polytropos";  // the folder name: the Desktop pairs this half with the Python plugin and its API by it
const PAGE = "/polytropos";
const POLL_MS = 30000;
