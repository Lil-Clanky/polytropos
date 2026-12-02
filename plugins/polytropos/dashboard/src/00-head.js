/* Polytropos tab for Hermes's web dashboard: status, what needs attention, the routing log with a route map per
   request, models, free quota, Polymetis's skill choices, memory and settings. Plain React through Hermes's plugin
   SDK, no bundler. All text is set as text, never as HTML.

   The files in src/ share one scope: scripts/build_dashboard.py joins them in name order into dist/index.js, inside
   one function. This file comes first and defines what every other file uses. docs/dev/dashboard.md has the map. */
const SDK = window.__HERMES_PLUGIN_SDK__;
if (!SDK || !window.__HERMES_PLUGINS__) return;
const React = SDK.React;
const h = React.createElement;
const { useState, useEffect, useRef, useMemo, useCallback, useLayoutEffect } = React;
