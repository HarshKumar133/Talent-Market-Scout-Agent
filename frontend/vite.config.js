export default {
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/architecture": "http://127.0.0.1:8000",
      "/docs": "http://127.0.0.1:8000",
    },
  },
};
