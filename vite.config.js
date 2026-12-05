import {defineConfig} from 'vite';
export default defineConfig({build:{outDir:'web/dist',emptyOutDir:true},server:{proxy:{'/api':'http://127.0.0.1:8080','/login':'http://127.0.0.1:8080','/s/':'http://127.0.0.1:8080'}}});
