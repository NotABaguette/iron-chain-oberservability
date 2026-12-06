import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// Vazirmatn variable font, bundled from node_modules (no CDN).
import 'vazirmatn/Vazirmatn-Variable-font-face.css';
import './styles/global.css';
import App from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
