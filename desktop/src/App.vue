<template>
  <LoginView v-if="!session" @logged-in="onLoggedIn" />
  <ChatView v-else :session="session" @logout="onLogout" />
</template>

<script setup>
import { onMounted, ref } from 'vue';
import LoginView from './views/LoginView.vue';
import ChatView from './views/ChatView.vue';
import { initBackend } from './api';

const session = ref(null);

onMounted(initBackend);

function onLoggedIn(value) {
  session.value = value;
}

function onLogout() {
  session.value = null;
}
</script>
