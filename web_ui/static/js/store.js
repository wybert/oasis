export const state = {
  db: localStorage.getItem('oasis_web_db') || '',
  autoRefresh: false,
  route: 'dashboard',
  dbList: [],
  graphInstance: null,
  feed: { page: 1, page_size: 20, q: '', type: 'all', sort: 'latest', min_t: '', max_t: '', user_id: '' },
  agents: { q: '', sort: 'followers', userId: null, tab: 'trace' },
  net: { type: 'follow', maxNodes: 250 },
  prop: { postId: null },
  drawerToken: 0,
};
