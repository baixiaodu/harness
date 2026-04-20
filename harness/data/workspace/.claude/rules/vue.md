# Vue3 Frontend Standards

## TypeScript

- Strict mode enabled — no `any`, no `@ts-ignore`
- Use `<script lang="ts">` in all `.vue` components
- Define component props with `defineProps<{...}>()`
- Define emits with `defineEmits<{...}>()`

## Project Structure

```
src/
  assets/           # Static assets
  components/       # Reusable components
  views/            # Page-level components
  router/           # Vue Router config
  stores/           # Pinia stores
  composables/      # Reusable composables
  utils/            # Utility functions
  types/            # TypeScript types
```

## Component Pattern

- Use Composition API with `<script setup>`
- Prefer composables over mixins
- Keep components focused (single responsibility)
- Add `data-testid` to interactive elements for testing

```vue
<template>
  <a-button
    @click="handleClick"
    data-testid="submit-button"
    :loading="loading"
  >
    {{ label }}
  </a-button>
</template>

<script setup lang="ts">
import { computed } from 'vue'

interface Props {
  label: string
  loading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
})

const emit = defineEmits<{
  click: [event: MouseEvent]
}>()

const handleClick = (event: MouseEvent) => {
  emit('click', event)
}
</script>
```

## State Management (Pinia)

- Use Pinia stores for global state
- Colocate state with feature when possible
- Use actions for mutations, getters for derived state

```typescript
import { defineStore } from 'pinia'

interface User {
  id: number
  email: string
  name: string | null
}

export const useUserStore = defineStore('user', {
  state: (): { user: User | null } => ({ user: null }),
  
  getters: {
    isLoggedIn: (state) => state.user !== null,
  },
  
  actions: {
    setUser(user: User | null) {
      this.user = user
    },
  },
})
```

## UI Components (Ant Design Vue)

- Use `ant-design-vue` v4+ components
- Import components on demand
- Follow Ant Design guidelines for spacing and layout

## HTTP Client (Axios)

- Create axios instance with base URL
- Add interceptors for auth tokens
- Handle errors consistently

```typescript
import axios from 'axios'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    console.error('API error:', error)
    return Promise.reject(error)
  }
)
```

## Testing

- Use Vitest for unit tests
- Use Vue Test Utils for component tests
- Test user interactions, not implementation
- Add `data-testid` to all interactive elements

### data-testid Naming Convention

```
{component}-{element}-{action/state}
```

| Element | Naming Pattern | Example |
|---------|---------------|---------|
| Page container | `page-{name}` | `page-login` |
| Form | `form-{name}` | `form-login` |
| Input | `input-{context}-{field}` | `input-login-email` |
| Button | `button-{context}-{action}` | `button-login-submit` |
| Select | `select-{context}-{field}` | `select-user-role` |
| Table | `table-{entity}-list` | `table-user-list` |
| Table row | `table-row-{entity}-{index}` | `table-row-user-0` |
| Table cell | `cell-{entity}-{field}-{id}` | `cell-user-email-123` |
| Dialog | `dialog-{entity}-{action}` | `dialog-user-create` |
| Menu item | `menu-item-{entity}` | `menu-item-settings` |
| Error message | `{context}-error-message` | `login-error-message` |
| Loading state | `{context}-loading` | `user-list-loading` |
| Empty state | `{context}-empty-state` | `user-list-empty-state` |

### Example Implementation

```vue
<template>
  <div data-testid="page-login">
    <form data-testid="form-login" @submit.prevent="handleSubmit">
      <a-input
        v-model="email"
        placeholder="邮箱"
        data-testid="input-login-email"
      />
      <a-input
        v-model="password"
        type="password"
        placeholder="密码"
        data-testid="input-login-password"
      />
      <a-button
        type="primary"
        html-type="submit"
        :loading="isLoading"
        data-testid="button-login-submit"
      >
        {{ isLoading ? '登录中...' : '登录' }}
      </a-button>
      
      <!-- Conditional rendering elements also need data-testid -->
      <div
        v-if="error"
        data-testid="login-error-message"
        class="error-text"
      >
        {{ error }}
      </div>
      <div
        v-if="isLoading"
        data-testid="login-loading-spinner"
      >
        加载中...
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

const email = ref('')
const password = ref('')
const isLoading = ref(false)
const error = ref('')

const handleSubmit = async () => {
  isLoading.value = true
  try {
    // login logic
  } catch (e) {
    error.value = '登录失败'
  } finally {
    isLoading.value = false
  }
}
</script>
```

### Array/List Rendering

```vue
<template>
  <table data-testid="table-user-list">
    <tbody>
      <!-- MUST provide both index and ID for array rendering -->
      <tr
        v-for="(user, index) in users"
        :key="user.id"
        data-testid="table-row-user-${index}"
        :data-user-id="user.id"
      >
        <td data-testid="cell-user-name-${user.id}">{{ user.name }}</td>
        <td data-testid="cell-user-email-${user.id}">{{ user.email }}</td>
        <td>
          <a-button
            data-testid="button-user-edit-${user.id}"
            @click="editUser(user.id)"
          >
            编辑
          </a-button>
        </td>
      </tr>
    </tbody>
  </table>
</template>
```
