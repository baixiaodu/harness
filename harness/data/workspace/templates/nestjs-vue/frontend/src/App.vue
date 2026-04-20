<template>
  <div class="app-layout">
    <Header />
    <Navigation />
    <main class="app-main">
      <router-view />
    </main>
  </div>
</template>

<script lang="ts" setup>
import Header from './components/layout/Header.vue'
import Navigation from './components/layout/Navigation.vue'
</script>

<style>
body {
  margin: 0;
  font-family: "Microsoft YaHei", sans-serif;
  background-color: var(--bg-color);
}

a {
  text-decoration: none;
  transition: var(--transition-normal);
}

.app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-main {
  flex: 1;
}
</style>
