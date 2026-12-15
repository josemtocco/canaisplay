import unittest
from gerar_m3u import update_state, ident, playlist, parse_listing, drm, local_url

PAGE='https://canaisplayfm.shop/canal'
ACTIVE={'page':PAGE,'name':'Canal Á & B','categories':['Esportes','Ao vivo'],'logo':'','status':'active','stream':'https://example.org/live.m3u8','referer':PAGE}
class Rules(unittest.TestCase):
    def initial(self): return update_state({}, {PAGE:ACTIVE}, True)[0]
    def test_add_new(self): self.assertEqual(len(self.initial()),1)
    def test_six_failures_only(self):
        state=self.initial()
        for n in range(1,7):
            state,removed=update_state(state,{PAGE:{**ACTIVE,'status':'inactive'}},True)
            self.assertEqual(bool(state),n<6)
    def test_success_resets(self):
        state=self.initial()
        for _ in range(5): state,_=update_state(state,{PAGE:{**ACTIVE,'status':'inactive'}},True)
        state,_=update_state(state,{PAGE:ACTIVE},True)
        self.assertEqual(state[ident(PAGE)]['failures'],0)
    def test_unknown_never_counts(self):
        state=self.initial()
        for _ in range(8): state,_=update_state(state,{PAGE:{**ACTIVE,'status':'unknown'}},True)
        self.assertEqual(state[ident(PAGE)]['failures'],0)
    def test_partial_never_counts(self):
        state=self.initial()
        for _ in range(8): state,_=update_state(state,{PAGE:{**ACTIVE,'status':'inactive'}},False)
        self.assertEqual(state[ident(PAGE)]['failures'],0)
    def test_absence_six_complete(self):
        state=self.initial()
        for n in range(1,7):
            state,_=update_state(state,{},True);self.assertEqual(bool(state),n<6)
    def test_preserve_url_on_error(self):
        state,_=update_state(self.initial(),{PAGE:{**ACTIVE,'status':'unknown'}},False)
        self.assertEqual(state[ident(PAGE)]['stream'],ACTIVE['stream'])
    def test_drm_suppression_and_recovery(self):
        state,_=update_state(self.initial(),{PAGE:{**ACTIVE,'status':'drm'}},True)
        self.assertNotIn(ACTIVE['stream'],playlist(state))
        state,_=update_state(state,{PAGE:ACTIVE},True)
        self.assertIn(ACTIVE['stream'],playlist(state))
    def test_names_groups_and_utf8(self):
        text=playlist(self.initial())
        self.assertIn('Canal Á & B',text); self.assertIn('group-title="Esportes"',text)
        self.assertIn('#EXTGRP:Ao vivo',text); self.assertEqual(text.count('#EXTINF:'),2)
    def test_pagination_and_categories(self):
        text='''<div class="item-wd"><a rel="bookmark" href="/canal">Canal X</a><div class="cat-links-wd"><a rel="cat" href="/campeonatos/copa">Copa</a></div></div><a href="?paged=2">Próxima</a>'''
        items,links,dynamic=parse_listing(text,PAGE)
        self.assertEqual(items[PAGE]['categories'],['Copa']);self.assertIn(PAGE+'?paged=2',links)
    def test_dynamic_button(self):
        self.assertTrue(parse_listing('<button>Carregar mais</button>',PAGE)[2])
    def test_drm_detection(self):
        self.assertTrue(drm('<ContentProtection schemeIdUri="urn:uuid:x"/>'))
        self.assertTrue(drm('#EXT-X-KEY:METHOD=SAMPLE-AES'))
        self.assertFalse(drm('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key"'))
    def test_sitemap_domain_normalization(self):
        self.assertEqual(local_url('https://canaisplay.shop/canal'),PAGE)
        self.assertIsNone(local_url('https://unrelated.example/canal'))

if __name__=='__main__': unittest.main()
