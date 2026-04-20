<template>
  <header class="site-header">
    <div class="site-header__left">
      <img
        src="/assets/CR-Shanghai_logo.png"
        alt="Logo"
        class="site-header__logo"
      >
      <div class="site-header__company">
        <span class="site-header__company-cn">中国铁路上海局集团有限公司</span>
        <span class="site-header__company-en">China Railway Shanghai Group Co., Ltd.</span>
      </div>
      <div class="site-header__title">
        机关公开招聘管理系统
      </div>
    </div>
    <div class="site-header__right">
      <RouterLink
        to="/login"
        class="site-header__btn site-header__btn--login"
      >
        登录
      </RouterLink>
      <RouterLink
        to="/register"
        class="site-header__btn site-header__btn--register"
      >
        注册
      </RouterLink>
    </div>
  </header>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
</script>

<style scoped>
.site-header {
  background: var(--bg-white);
  padding: 10px 5%;
  border-bottom: 2px solid var(--railway-red);
  display: flex;
  justify-content: space-between;
  align-items: center;
  box-shadow: var(--shadow-md);
  position: sticky;
  top: 0;
  z-index: var(--z-sticky);
}

.site-header__left {
  display: flex;
  align-items: center;
}

.site-header__logo {
  width: 40px;
  height: 40px;
  margin-right: 15px;
  object-fit: contain;
}

.site-header__company {
  display: flex;
  flex-direction: column;
}

.site-header__company-cn {
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-bold);
  color: var(--text-primary);
  display: block;
}

.site-header__company-en {
  font-size: 9px;
  color: var(--text-muted);
  display: block;
  text-transform: uppercase;
}

.site-header__title {
  margin-left: 20px;
  padding-left: 20px;
  border-left: 1px solid var(--border-color);
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-bold);
  color: var(--railway-red);
}

.site-header__right {
  display: flex;
  gap: var(--spacing-sm);
}

.site-header__btn {
  padding: 6px 20px;
  border-radius: var(--radius-full);
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-bold);
  cursor: pointer;
  border: 1px solid var(--railway-red);
  text-decoration: none;
  transition: var(--transition-normal);
}

.site-header__btn--login {
  background: var(--railway-red);
  color: var(--bg-white);
}

.site-header__btn--login:hover {
  background: var(--railway-red-hover);
}

.site-header__btn--register {
  color: var(--railway-red);
  background: var(--bg-white);
}

.site-header__btn--register:hover {
  background: var(--railway-red);
  color: var(--bg-white);
}
</style>
