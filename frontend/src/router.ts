import { createRouter, createWebHistory } from 'vue-router'

import EventsView from './views/EventsView.vue'
import OverviewView from './views/OverviewView.vue'
import PathsView from './views/PathsView.vue'
import QoSView from './views/QoSView.vue'
import TopologyView from './views/TopologyView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/topology' },
    { path: '/topology', name: 'topology', component: TopologyView },
    { path: '/overview', name: 'overview', component: OverviewView },
    { path: '/paths', name: 'paths', component: PathsView },
    { path: '/qos', name: 'qos', component: QoSView },
    { path: '/events', name: 'events', component: EventsView },
    { path: '/:pathMatch(.*)*', redirect: '/topology' },
  ],
})
