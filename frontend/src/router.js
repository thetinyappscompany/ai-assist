import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/instances' },
  {
    path: '/instances',
    name: 'Instances',
    component: () => import('@/pages/Instances.vue'),
  },
  {
    path: '/instances/:id',
    name: 'InstanceDetail',
    component: () => import('@/pages/InstanceDetail.vue'),
    props: true,
  },
  {
    path: '/usage',
    name: 'Usage',
    component: () => import('@/pages/Usage.vue'),
  },
  {
    path: '/billing',
    name: 'Billing',
    component: () => import('@/pages/Billing.vue'),
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('@/pages/Settings.vue'),
  },
  {
    path: '/messages',
    name: 'Messages',
    component: () => import('@/pages/Messages.vue'),
  },
]

export default createRouter({
  history: createWebHistory('/wa'),
  routes,
})
