import '../../design/ledger/tokens.css';
import './app.css';
import { mount } from 'svelte';
import App from './App.svelte';

const target = document.querySelector('#app');
if (!target) throw new Error('The page has no #app element.');

mount(App, { target });
