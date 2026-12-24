import itertools
import unittest
from tracepilot.attribution import decompose
from tests.test_investigator import check, snapshot


class Attribution(unittest.TestCase):
    def test_joint_additive_and_withdrawal(self):
        b = check(snapshot("joint"))
        x = b["experiment"]["attribution"]
        self.assertEqual(x["loss_shapley"], {"input":35, "filter":85})
        self.assertEqual(x["interaction_loss"], 0)
        self.assertEqual(x["kind"], "multiple")
        self.assertIsNone(b["report"]["root_cause"])
        self.assertEqual(set(b["report"]["diagnosis"]["causes"]),{"configuration","input_shift"})
        self.assertEqual(b["withdrawals"]["changes"]["diagnosis"]["kind"], "insufficient")

    def test_synergy(self):
        x = decompose([[16,14],[12,0]])
        self.assertEqual((x["kind"],x["interaction_loss"]), ("interacting",10))
        self.assertEqual(x["loss_shapley"], {"input":9, "filter":7})
        self.assertEqual(x["order_ranges"]["filter"],[2,12])

    def test_antagonism(self):
        x = decompose([[19,0],[0,0]])
        self.assertEqual(x["interaction_loss"],-19)
        self.assertEqual(x["loss_shapley"], {"input":9.5, "filter":9.5})

    def test_protection_and_zero(self):
        x = decompose([[10,14],[3,7]])
        self.assertEqual(x["loss_shapley"], {"input":7, "filter":-4})
        self.assertEqual(x["protective"], ["filter"])
        self.assertEqual(decompose([[5,5],[5,5]])["kind"], "zero_effect")
        self.assertEqual(decompose([[0,3],[7,10]])["kind"], "protective")
        self.assertEqual(decompose([[6,0],[6,0]])["kind"],"single")

    def test_reversal(self):
        x = decompose([[10,12],[9,0]])
        self.assertEqual(x["kind"],"ambiguous")
        self.assertEqual(x["reversing"],["filter"])
        self.assertEqual(x["order_ranges"]["filter"],[-2,9])

    def test_incomplete(self):
        for m in [None, [], [[1,0]], [[1,0],[1,None]], [[2,1],[1,-1]], [[1,True],[1,0]]]:
            self.assertIsNone(decompose(m)["loss_shapley"])
            self.assertEqual(decompose(m)["kind"], "insufficient")

    def test_efficiency_and_symmetry(self):
        for a,b,c,d in itertools.product(range(5),repeat=4):
            x=decompose([[a,b],[c,d]])
            y=decompose([[a,c],[b,d]])
            self.assertEqual(sum(x["loss_shapley"].values()),a-d)
            self.assertEqual(x["loss_shapley"]["input"],y["loss_shapley"]["filter"])
            self.assertEqual(x["interaction_loss"],y["interaction_loss"])
