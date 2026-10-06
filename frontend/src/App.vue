<template>
  <div class="flex h-screen w-screen bg-surface-white text-ink-gray-9">
    <AppSidebar />
    <main class="flex flex-1 flex-col overflow-hidden">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import AppSidebar from '@/components/AppSidebar.vue'
</script>
