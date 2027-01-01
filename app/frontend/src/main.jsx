import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/lato/400.css';
import '@fontsource/lato/700.css';
import '@fontsource/lato/900.css';
import './styles.css';
import './ontwerp.css';   // v2.158: nieuwe opmaak zonder cascade-laag, gaat altijd over styles.css (@layer oud) heen
import './tooltip.js';
import './schrijfhulp.js';
import './klembord.js';
import App from './App.jsx';

createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>);
