<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  AlertTriangle,
  CheckCircle2,
  KeyRound,
  Loader2,
  UserX,
  X,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
const activeTab = ref<"password" | "delete">("password");

const currentPassword = ref("");
const newPassword = ref("");
const confirmPassword = ref("");
const deletePassword = ref("");

const submitting = ref(false);
const localError = ref<string | null>(null);
const successMessage = ref<string | null>(null);

const userInitial = computed(() =>
  (store.currentUser?.username?.[0] ?? "U").toUpperCase()
);

function resetForm(): void {
  currentPassword.value = "";
  newPassword.value = "";
  confirmPassword.value = "";
  deletePassword.value = "";
  localError.value = null;
  successMessage.value = null;
}

function closeModal(): void {
  if (submitting.value) return;
  store.isAccountModalOpen = false;
}

watch(
  () => store.isAccountModalOpen,
  (open) => {
    if (open) {
      activeTab.value = "password";
      resetForm();
    }
  }
);

function switchTab(tab: "password" | "delete"): void {
  if (submitting.value) return;
  activeTab.value = tab;
  resetForm();
}

function formatError(raw: string): string {
  const lower = raw.toLowerCase();
  if (lower.includes("current password is incorrect")) {
    return "当前密码不正确";
  }
  if (lower.includes("must differ from current password")) {
    return "新密码不能与当前密码相同";
  }
  if (lower.includes("last administrator")) {
    return "不能注销系统中最后一个管理员账号";
  }
  if (lower.includes("at least 8 characters")) {
    return "新密码至少需要 8 位字符";
  }
  return raw;
}

function handleKeydown(e: KeyboardEvent): void {
  if (e.key === "Escape" && store.isAccountModalOpen) {
    closeModal();
  }
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));

async function submitPasswordChange(): Promise<void> {
  localError.value = null;
  successMessage.value = null;

  if (!currentPassword.value) {
    localError.value = "请输入当前密码";
    return;
  }
  if (newPassword.value.length < 8) {
    localError.value = "新密码至少需要 8 位字符";
    return;
  }
  if (newPassword.value !== confirmPassword.value) {
    localError.value = "两次输入的新密码不一致";
    return;
  }
  if (newPassword.value === currentPassword.value) {
    localError.value = "新密码不能与当前密码相同";
    return;
  }

  submitting.value = true;
  try {
    await store.changePassword(currentPassword.value, newPassword.value);
    currentPassword.value = "";
    newPassword.value = "";
    confirmPassword.value = "";
    successMessage.value = "密码已更新，其他设备的登录会话已自动失效。";
  } catch (err) {
    localError.value = formatError((err as Error).message);
  } finally {
    submitting.value = false;
  }
}

async function submitAccountDeletion(): Promise<void> {
  localError.value = null;
  if (!deletePassword.value) {
    localError.value = "请输入当前密码以确认注销";
    return;
  }

  submitting.value = true;
  try {
    await store.deleteAccount(deletePassword.value);
  } catch (err) {
    localError.value = formatError((err as Error).message);
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.isAccountModalOpen && store.currentUser && !store.isDemoMode"
      class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 backdrop-blur-[2px] p-4"
      @click.self="closeModal"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="账号设置"
        class="w-full max-w-md rounded-2xl bg-white border border-slate-200/90 shadow-2xl overflow-hidden"
      >
        <!-- Header -->
        <div
          class="px-6 py-4 border-b border-slate-100 flex items-center justify-between gap-3"
        >
          <div class="flex items-center gap-3 min-w-0">
            <div
              class="h-9 w-9 rounded-full bg-slate-100 border border-slate-200 text-slate-700 text-xs font-semibold inline-flex items-center justify-center shrink-0"
            >
              {{ userInitial }}
            </div>
            <div class="min-w-0">
              <h2 class="text-sm font-semibold text-slate-900 truncate">
                {{ store.currentUser.username }}
              </h2>
              <p class="text-xs text-slate-500 mt-0.5">
                {{ store.currentUser.role === "ADMIN" ? "管理员" : "普通用户" }}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="关闭"
            class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer shrink-0"
            @click="closeModal"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="p-6 space-y-5">
          <!-- Segmented Switch -->
          <div class="grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-100">
            <button
              type="button"
              class="h-8 text-xs font-medium rounded-lg inline-flex items-center justify-center gap-1.5 transition cursor-pointer"
              :class="
                activeTab === 'password'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-500 hover:text-slate-700'
              "
              @click="switchTab('password')"
            >
              <KeyRound class="w-3.5 h-3.5" />
              <span>修改密码</span>
            </button>
            <button
              type="button"
              class="h-8 text-xs font-medium rounded-lg inline-flex items-center justify-center gap-1.5 transition cursor-pointer"
              :class="
                activeTab === 'delete'
                  ? 'bg-white text-rose-600 shadow-xs'
                  : 'text-slate-500 hover:text-slate-700'
              "
              @click="switchTab('delete')"
            >
              <UserX class="w-3.5 h-3.5" />
              <span>注销账号</span>
            </button>
          </div>

          <!-- Change Password Tab -->
          <form
            v-if="activeTab === 'password'"
            class="space-y-4"
            @submit.prevent="submitPasswordChange"
          >
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                当前密码
              </label>
              <input
                v-model="currentPassword"
                type="password"
                required
                autocomplete="current-password"
                placeholder="请输入当前密码"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
              />
            </div>

            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                新密码
              </label>
              <input
                v-model="newPassword"
                type="password"
                required
                minlength="8"
                autocomplete="new-password"
                placeholder="至少 8 位字符"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
              />
            </div>

            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                确认新密码
              </label>
              <input
                v-model="confirmPassword"
                type="password"
                required
                minlength="8"
                autocomplete="new-password"
                placeholder="再次输入新密码"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
              />
            </div>

            <p
              v-if="localError"
              class="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5"
            >
              {{ localError }}
            </p>

            <p
              v-if="successMessage"
              class="text-xs text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5 flex items-center gap-2"
            >
              <CheckCircle2 class="w-4 h-4 shrink-0" />
              <span>{{ successMessage }}</span>
            </p>

            <div class="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                class="h-9 px-4 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-100 inline-flex items-center justify-center transition cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="h-9 px-5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
              >
                <Loader2 v-if="submitting" class="w-3.5 h-3.5 animate-spin" />
                <span>保存密码</span>
              </button>
            </div>
          </form>

          <!-- Delete Account Tab -->
          <form
            v-else
            class="space-y-4"
            @submit.prevent="submitAccountDeletion"
          >
            <div
              class="rounded-xl bg-rose-50/80 border border-rose-200/80 px-3.5 py-3 flex items-start gap-2.5 text-xs text-rose-700 leading-relaxed"
            >
              <AlertTriangle class="w-4 h-4 shrink-0 mt-0.5 text-rose-500" />
              <div class="space-y-1">
                <p>
                  注销后将永久删除当前账号及名下全部数据集、评论与分析记录，且无法恢复。
                </p>
                <p v-if="store.currentUser.role === 'ADMIN'" class="text-rose-600/90">
                  系统唯一管理员账号受保护，无法直接注销。
                </p>
              </div>
            </div>

            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                输入当前密码确认
              </label>
              <input
                v-model="deletePassword"
                type="password"
                required
                autocomplete="current-password"
                placeholder="请输入当前密码"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-rose-400 focus:ring-4 focus:ring-rose-500/10 focus:outline-none transition"
              />
            </div>

            <p
              v-if="localError"
              class="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5"
            >
              {{ localError }}
            </p>

            <div class="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                class="h-9 px-4 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-100 inline-flex items-center justify-center transition cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting || !deletePassword"
                class="h-9 px-5 rounded-xl bg-rose-600 hover:bg-rose-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
              >
                <Loader2 v-if="submitting" class="w-3.5 h-3.5 animate-spin" />
                <span>确认注销</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  </Teleport>
</template>
