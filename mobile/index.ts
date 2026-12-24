import './src/background.ts';                       // must run before the app draws, so Android can start it alone
import { registerRootComponent } from 'expo';
import App from './App.tsx';

registerRootComponent(App);
