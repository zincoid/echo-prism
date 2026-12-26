<script setup lang="ts">
import { ref } from "vue";
import { Layers, Loader2, Sparkles } from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
const mode = ref<"login" | "register">("login");
const username = ref("");
const password = ref("");
const confirmPassword = ref("");
const localError = ref<string | null>(null);

function switchMode(next: "login" | "register"): void {
  mode.value = next;
  confirmPassword.value = "";
  localError.value = null;
  store.clearError();
}

async function handleSubmit(): Promise<void> {
  localError.value = null;
  if (!username.value.trim() || password.value.length < 8) return;
  if (mode.value === "register" && password.value !== confirmPassword.value) {
    localError.value = "两次输入的密码不一致";
    return;
  }
  await store.authenticate(mode.value, username.value.trim(), password.value);
}
</script>

<template>
  <div
    class="min-h-screen flex items-center justify-center px-4 py-12 bg-[#F8FAFC] relative overflow-hidden"
  >
    <!-- Subtle Soft Ambient Glow -->
    <div
      class="pointer-events-none absolute -top-32 left-1/2 -translate-x-1/2 w-[640px] h-[320px] rounded-full bg-indigo-100/70 blur-3xl"
    ></div>

    <div
      class="relative w-full max-w-[420px] rounded-2xl bg-white border border-slate-200/80 p-8 shadow-[0_12px_40px_-12px_rgba(15,23,42,0.08)]"
    >
      <div class="flex items-center gap-3 mb-7">
        <div
          class="h-10 w-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-xs"
        >
          <Layers class="w-5 h-5" />
        </div>
        <div>
          <h1 class="text-xl font-bold tracking-tight text-slate-900">
            EchoPrism
          </h1>
          <p class="text-xs text-slate-500 mt-0.5">
            多源内容数据与互动评论归因工作台
          </p>
        </div>
      </div>

      <div class="grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-100 mb-6">
        <button
          type="button"
          class="h-8 text-xs font-medium rounded-lg inline-flex items-center justify-center transition cursor-pointer"
          :class="
            mode === 'login'
              ? 'bg-white text-slate-900 shadow-xs'
              : 'text-slate-500 hover:text-slate-800'
          "
          @click="switchMode('login')"
        >
          登录
        </button>
        <button
          type="button"
          class="h-8 text-xs font-medium rounded-lg inline-flex items-center justify-center transition cursor-pointer"
          :class="
            mode === 'register'
              ? 'bg-white text-slate-900 shadow-xs'
              : 'text-slate-500 hover:text-slate-800'
          "
          @click="switchMode('register')"
        >
          注册
        </button>
      </div>

      <form class="space-y-4" @submit.prevent="handleSubmit">
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1.5">
            用户名
          </label>
          <input
            v-model="username"
            type="text"
            required
            minlength="3"
            autocomplete="username"
            placeholder="3-32 位字母、数字或下划线"
            class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
          />
        </div>

        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1.5">
            密码
          </label>
          <input
            v-model="password"
            type="password"
            required
            minlength="8"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            placeholder="至少 8 位字符"
            class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
          />
        </div>

        <div v-if="mode === 'register'">
          <label class="block text-xs font-medium text-slate-700 mb-1.5">
            确认密码
          </label>
          <input
            v-model="confirmPassword"
            type="password"
            required
            minlength="8"
            autocomplete="new-password"
            placeholder="再次输入密码"
            class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
          />
        </div>

        <p
          v-if="localError || store.errorMessage"
          class="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5"
        >
          {{ localError || store.errorMessage }}
        </p>

        <button
          type="submit"
          :disabled="store.isBusy"
          class="h-10 w-full rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-medium text-sm shadow-xs inline-flex items-center justify-center gap-2 transition cursor-pointer"
        >
          <Loader2 v-if="store.isBusy" class="w-4 h-4 animate-spin" />
          <span>{{ mode === "login" ? "登录" : "注册并登录" }}</span>
        </button>
      </form>

      <div class="relative my-6">
        <div class="absolute inset-0 flex items-center">
          <div class="w-full border-t border-slate-200"></div>
        </div>
        <div class="relative flex justify-center text-xs">
          <span class="bg-white px-3 text-slate-400">或 快速预览</span>
        </div>
      </div>

      <button
        type="button"
        class="h-10 w-full inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50/70 hover:bg-slate-100 text-slate-700 text-xs font-medium transition cursor-pointer"
        @click="store.enterDemoMode()"
      >
        <Sparkles class="w-4 h-4 text-indigo-600" />
        <span>体验离线演示</span>
      </button>
    </div>
  </div>
</template>
