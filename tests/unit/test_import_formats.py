import unittest

from backend.app.import_formats import MAX_NATIVE_ROWS, parse_native


BP = "Accession,Residue,BepiPred-3.0 score,BepiPred-3.0 linear epitope score\n"
ED = "#Gene_ID\tstart\tend\tsequence\tscore\n"
DT = "pdb,res_id,residue,DiscoTope-3.0_score,calibrated_score,epitope,alphafold_struc_flag\n"
GRAPH = "resn,score,is epitope\n"
SCAN = "Model,Chain,Residue Index,Sequence,Binding site probability\n"


class NativeImportTests(unittest.TestCase):
    def test_bepipred_records_keep_scores_and_per_accession_position(self):
        rows = parse_native("bepipred3", "\ufeff" + BP + '"a,b",A,0.9, 0.7\r\n"a,b",G,0.8,0.2\r\nx,C,0.1,0')
        self.assertEqual([(r["target"], r["start"]) for r in rows], [("a,b", 1), ("a,b", 2), ("x", 1)])
        self.assertEqual(rows[0]["score"], 0.9)
        self.assertEqual(rows[0]["extra_scores"], {"BepiPred-3.0 linear epitope score": 0.7})
        self.assertEqual([r["source_row"] for r in rows], [2, 3, 4])
        self.assertTrue(all(r["called"] is None for r in rows))

    def test_native_interval_and_empty_interval_table(self):
        self.assertEqual(parse_native("epidope", ED.rstrip()), [])
        row, = parse_native("epidope", ED + "protein_1\t8\t16\tACDEFGHIK\t0.84")
        self.assertEqual((row["target"], row["start"], row["end"], row["score"]), ("protein_1", 8, 16, 0.84))
        self.assertEqual((row["kind"], row["sequence"], row["coordinate_basis"]), ("interval", "ACDEFGHIK", "sequence"))
        self.assertIs(row["called"], True)

    def test_discotope_preserves_call_at_rounding_boundary_and_structure_label(self):
        a, b = parse_native("discotope3", DT + "my_file_A,14,A,0.7,0.90000,False,0\nmy_file_A,15,C,0.9,0.90000,True,0")
        self.assertIs(a["called"], False)
        self.assertIs(b["called"], True)
        self.assertEqual(a["target"], "my_file_A")
        self.assertEqual((a["model"], a["chain"]), ("", ""))
        self.assertEqual((a["coordinate_basis"], a["start"], a["end"]), ("discotope3_relative", 14, 14))
        self.assertEqual(a["extra_scores"], {"DiscoTope-3.0_score": 0.7})
        self.assertEqual((a["score_name"], a["score"]), ("calibrated_score", 0.9))
        self.assertEqual(a["structure_origin"], "solved")

    def test_discotope_score_only_native_variant(self):
        source = "pdb,res_id,residue,DiscoTope-3.0_score,rsa,pLDDTs,length,alphafold_struc_flag\n"
        row, = parse_native("discotope3", source + "synthetic_A,4,A,0.7,0.2,88,1,1")
        self.assertIsNone(row["called"])
        self.assertEqual((row["score_name"], row["score"], row["structure_origin"]), ("DiscoTope-3.0_score", 0.7, "alphafold"))

    def test_graphbepi_preserves_explicit_target_and_native_call(self):
        rows = parse_native("graphbepi", GRAPH + "A,0.8,False\nG,0.2,True", target_id="specimen-A")
        self.assertEqual([(r["target"], r["coordinate_basis"], r["start"], r["sequence"], r["score"], r["called"])
                          for r in rows], [("specimen-A", "graphbepi_row", 1, "A", 0.8, False),
                                          ("specimen-A", "graphbepi_row", 2, "G", 0.2, True)])
        with self.assertRaisesRegex(ValueError, "flag"):
            parse_native("graphbepi", GRAPH + "A,0.8,probably", target_id="specimen-A")

    def test_scannet_keeps_reported_model_chain_and_residue_labels(self):
        source = SCAN + "0,A,-3,R,0.123\n0,A,12,G,0.842\n0,A,12A,A,0.301\n1,A,12,C,0.421\n0,B,12,Y,0.551\n , ,1,X,0.2"
        rows = parse_native("scannet", source, target_id="sample")
        self.assertTrue(all(r["called"] is None and r["coordinate_basis"] == "scannet_reported" for r in rows))
        self.assertEqual([(r["model"], r["chain"], r["start"], r["start_insertion"]) for r in rows],
                         [("0", "A", -3, ""), ("0", "A", 12, ""), ("0", "A", 12, "A"),
                          ("1", "A", 12, ""), ("0", "B", 12, ""), ("", "", 1, "")])
        self.assertEqual(rows[2]["native_position"], "12A")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            parse_native("scannet", source + "\n0,A,12A,A,0.301", target_id="sample")
        with self.assertRaisesRegex(ValueError, "header"):
            parse_native("scannet", SCAN.replace("Binding site probability", "Output 1"), target_id="sample")

    def test_missing_target_must_be_supplied_only_for_formats_that_omit_it(self):
        for method, text in (("scannet", SCAN), ("graphbepi", GRAPH)):
            with self.subTest(method=method), self.assertRaisesRegex(ValueError, "target identifier"):
                parse_native(method, text)
            with self.subTest(method=method), self.assertRaisesRegex(ValueError, "target identifier"):
                parse_native(method, text, target_id="bad\ntarget")
        with self.assertRaisesRegex(ValueError, "already reports"):
            parse_native("epidope", ED, target_id="ignored")

    def test_invalid_native_outputs_fail_atomically(self):
        cases = [
            ("unknown", ED),
            ("epidope", ED.replace("\t", ",")),
            ("epidope", ED + "x\t2\t4\tAC\t0.8"),
            ("epidope", ED + "x\t7\t6\t\t0.8"),
            ("epidope", ED + "x\t1\t2\tAC\tNaN"),
            ("epidope", ED + "\t1\t2\tAC\t0.9"),
            ("epidope", ED + "x\t1\t2\tAC\t0.9\nx\t1\t2\tAC\t0.8"),
            ("epidope", ED + '"unclosed\t1\t2\tAC\t0.9'),
            ("bepipred3", BP),
            ("bepipred3", BP + "x,A,0.2,0.3\ny,A,0.4,0.5\nx,C,0.3,0.1"),
            ("bepipred3", BP + "x,XX,0.2,0.3"),
            ("discotope3", DT + "x,10,C,0.1,nan,True,0"),
            ("discotope3", DT + "x,10,C,0.1,1.1,Y,0"),
            ("discotope3", DT + "x,10,C,0.1,1.1,True,x"),
            ("discotope3", DT + "x,10,C,0.1,1.1,True,0\nx,10,C,0.1,1.1,True,0"),
            ("discotope3", DT.replace("calibrated_score", "res_id")),
        ]
        for tool, source in cases:
            with self.subTest(tool=tool, source=source), self.assertRaises(ValueError):
                parse_native(tool, source)

    def test_file_limits(self):
        with self.assertRaisesRegex(ValueError, "10,000"):
            parse_native("bepipred3", BP + "x,A,0.1,0.1\n" * (MAX_NATIVE_ROWS + 1))
        with self.assertRaisesRegex(ValueError, "oversized"):
            parse_native("epidope", " " * (10 * 1024 * 1024 + 1))
