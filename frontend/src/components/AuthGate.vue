<script setup lang="ts">
import { ref } from "vue";
import { Layers, Sparkles } from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
const mode = ref<"login" | "register">("login");
const username = ref("");
const password = ref("");

async function handleSubmit(): Promise<void> {
  if (!username.value.trim() || password.value.length < 8) return;
  await store.authenticate(mode.value, username.value.trim(), password.value);
}
</script>

<template>
  <div class="min-h-screen flex items-center justify-center px-4 bg-slate-950">
    <div
      class="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl"
    >
      <div class="flex items-center gap-3 mb-6">
        <div
          class="h-10 w-10 rounded-xl bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-400"
        >
          <Layers class="w-5 h-5" />
        </div>
        <div>
          <h1 class="text-xl font-bold tracking-tight text-white">EchoPrism</h1>
          <p class="text-xs text-slate-400">
            多源内容数据与互动评论归因工作台
          </p>
        </div>
      </div>

      <div class="grid grid-cols-2 gap-1 p-1 rounded-lg bg-slate-950 mb-5">
        <button
          type="button"
          class="py-1.5 text-xs font-medium rounded-md transition cursor-pointer"
          :class="
            mode === 'login'
              ? 'bg-slate-800 text-white'
              : 'text-slate-400 hover:text-slate-200'
          "
          @click="mode = 'login'"
        >
          登录账号
        </button>
        <button
          type="button"
          class="py-1.5 text-xs font-medium rounded-md transition cursor-pointer"
          :class="
            mode === 'register'
              ? 'bg-slate-800 text-white'
              : 'text-slate-400 hover:text-slate-200'
          "
          @click="mode = 'register'"
        >
          注册新账号
        </button>
      </div>

      <form class="space-y-4" @submit.prevent="handleSubmit">
        <div>
          <label class="block text-xs text-slate-400 mb-1">用户名</label>
          <input
            v-model="username"
            type="text"
            required
            minlength="3"
            placeholder="3-32 位字母、数字或下划线"
            class="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">密码</label>
          <input
            v-model="password"
            type="password"
            required
            minlength="8"
            placeholder="至少 8 位字符"
            class="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <p
          v-if="store.errorMessage"
          class="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/20 rounded-lg px-3 py-2"
        >
          {{ store.errorMessage }}
        </p>

        <button
          type="submit"
          :disabled="store.isBusy"
          class="w-full rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 font-semibold py-2 text-sm transition cursor-pointer"
        >
          {{ mode === "login" ? "进入工作台" : "创建账号并进入" }}
        </button>
      </form>

      <div class="relative my-6">
        <div class="absolute inset-0 flex items-center">
          <div class="w-full border-t border-slate-800"></div>
        </div>
        <div class="relative flex justify-center text-xs">
          <span class="bg-slate-900 px-2 text-slate-500">或免后端快速预览</span>
        </div>
      </div>

      <button
        type="button"
        class="w-full flex items-center justify-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300 py-2 text-xs font-medium transition cursor-pointer"
        @click="store.enterDemoMode()"
      >
        <Sparkles class="w-4 h-4" />
        开启离线演示工作台 (?demo)
      </button>
    </div>
  </div>
</template>
