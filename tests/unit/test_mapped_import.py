import unittest

from app.mapped_import import MAX_ROWS, MAX_SET_SIZE, MAX_TOTAL_MEMBERS, parse_mapped


class MappedImportTests(unittest.TestCase):
    def test_preserves_explicit_calls_scores_and_provenance(self):
        table = "target,start,end,sequence,score,called\nA,1,2,Ac,-0.1,true\nA,3,3,D,0.99,false\n"
        first, second = parse_mapped(table)
        self.assertEqual(first, {
            "target": "A", "chain": "", "model": "", "coordinate_basis": "sequence",
            "start": 1, "end": 2, "start_insertion": "", "end_insertion": "",
            "kind": "interval", "sequence": "AC", "called": True, "score": -0.1, "score_name": "score", "source_row": 2,
        })
        self.assertFalse(second["called"])
        self.assertEqual(second["kind"], "residue")

    def test_unknown_call_even_with_interval_or_large_score(self):
        row, = parse_mapped("target,start,end,score\nX,5,8,1e8\n")
        self.assertIsNone(row["called"])
        self.assertEqual(row["score"], 1e8)

    def test_scoped_mapping_native_columns_bom_and_quoted_name(self):
        mapping = {"target": "Protein", "start": "From", "end": "To", "sequence": "Peptide",
                   "table_type": "reported_candidates"}
        row, = parse_mapped('\ufeffProtein\tFrom\tTo\tPeptide\r\n"Specimen, A"\t2\t3\tCA\r\n', mapping)
        self.assertEqual((row["target"], row["sequence"], row["called"]), ("Specimen, A", "CA", True))

    def test_capitalized_canonical_headers_preserve_distinct_structure_intervals(self):
        table = ("TARGET,start,Chain,Model,Coordinate_Basis,End,Called,Score\n"
                 "S,5,A,1,author,9,true,-0.5\nS,5,B,2,author,12,false,0.9\n")
        first, second = parse_mapped(table)
        self.assertEqual((first["chain"], first["model"], first["end"], first["called"], first["score_name"]),
                         ("A", "1", 9, True, "Score"))
        self.assertEqual((second["chain"], second["model"], second["end"], second["called"]),
                         ("B", "2", 12, False))
        self.assertEqual(first["kind"], "interval")
        with self.assertRaisesRegex(ValueError, "Specify coordinate_basis"):
            parse_mapped("target,start,Chain,Model,End,called\nS,5,A,1,8,true")

    def test_header_collisions_and_unmapped_endpoint_aliases_fail(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            parse_mapped("target,start,end,END\nS,5,5,8")
        table = "target,start,End Position\nS,5,8"
        with self.assertRaisesRegex(ValueError, "Map the source column"):
            parse_mapped(table)
        row, = parse_mapped(table, {"end": "End Position"})
        self.assertEqual((row["kind"], row["end"]), ("interval", 8))
        with self.assertRaisesRegex(ValueError, "Missing column"):
            parse_mapped(table, {"end": "end position"})
        with self.assertRaisesRegex(ValueError, "preserve its identity"):
            parse_mapped("target,start,Chain,OtherChain,coordinate_basis\nS,5,A,B,sequence",
                         {"chain": "OtherChain"})

    def test_author_identity_uses_insertion_and_preserves_blank_chain(self):
        fields = "target,start,end,chain,model,coordinate_basis,start_insertion,end_insertion\n"
        row, = parse_mapped(fields + "STRUCT,-2,-2,,2,author,A,B\n")
        self.assertEqual((row["start"], row["end"], row["kind"]), (-2, -2, "interval"))
        self.assertEqual((row["chain"], row["model"], row["start_insertion"], row["end_insertion"]),
                         ("", "2", "A", "B"))
        singleton, = parse_mapped(fields + "STRUCT,-2,,C,2,author,A,\n")
        self.assertEqual((singleton["kind"], singleton["end_insertion"]), ("residue", "A"))

    def test_header_only_succeeds_and_negative_candidate_declaration_fails(self):
        self.assertEqual(parse_mapped("target,start,called\n"), [])
        with self.assertRaisesRegex(ValueError, "negative call"):
            parse_mapped("target,start,called\nS,1,no\n", {"table_type": "reported_candidates"})

    def test_target_id_supplies_a_missing_column_and_checks_every_existing_value(self):
        rows = parse_mapped("start\n1\n4", target_id=" T ")
        self.assertEqual([row["target"] for row in rows], ["T", "T"])
        with self.assertRaisesRegex(ValueError, "Missing column for target"):
            parse_mapped("start\n1")
        self.assertEqual(parse_mapped("Target,start\nT,1", target_id="T")[0]["target"], "T")
        with self.assertRaisesRegex(ValueError, "Row 3.*does not match"):
            parse_mapped("Target,start\nT,1\nU,2", target_id="T")
        with self.assertRaisesRegex(ValueError, "Missing column for target"):
            parse_mapped("start\n1", {"target": "Protein"}, target_id="T")
        with self.assertRaisesRegex(ValueError, "Map the source column"):
            parse_mapped("Accession,start\nU,2", target_id="T")
        for invalid in ("", "  ", ".", "?", "T\n", "T" * 513, 1):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "target ID"):
                parse_mapped("target,start", target_id=invalid)

    def test_candidate_declaration_cannot_hide_call_or_score_aliases(self):
        table = "target,start,Is_Positive,Raw Score\nT,1,no,-0.05"
        mapping = {"table_type": "reported_candidates"}
        with self.assertRaisesRegex(ValueError, "Map the source column"):
            parse_mapped(table, mapping)
        mapping.update({"called": "Is_Positive", "score": "Raw Score"})
        with self.assertRaisesRegex(ValueError, "negative call"):
            parse_mapped(table, mapping)
        mapping["table_type"] = "observations"
        row, = parse_mapped(table, mapping)
        self.assertEqual((row["called"], row["score"], row["score_name"]), (False, -0.05, "Raw Score"))
        with self.assertRaisesRegex(ValueError, "Map the source column"):
            parse_mapped("target,start,RawScore\nT,2,-1")
        with self.assertRaisesRegex(ValueError, "negative-oriented"):
            parse_mapped("target,start,IsNegative\nT,2,true", {"called": "IsNegative"})

    def test_explicit_discontinuous_members_are_sorted_with_their_letters(self):
        rows = parse_mapped('Protein,Members,sequence,called\nT,"12,2,7",CAE,true\nT,12|2|8,,false\n',
                            {"target": "Protein", "residue_set": "Members"})
        first, second = rows
        self.assertEqual(first["members"], ["2", "7", "12"])
        self.assertEqual(first["sequence"], "AEC")
        self.assertEqual(second["members"], ["2", "8", "12"])
        for row in rows:
            self.assertEqual((row["kind"], row["start"], row["end"]), ("discontinuous", 2, 12))
        self.assertTrue(first["called"])
        self.assertFalse(second["called"])

    def test_author_set_accommodates_negative_and_inserted_members(self):
        row, = parse_mapped(
            "target,chain,model,coordinate_basis,residue_set,start,end,end_insertion\n"
            "P,B,3,author,12^A;12^2;-2;-2^B,-2,12,A"
        )
        self.assertEqual(row["members"], ["-2", "-2^B", "12^2", "12^A"])
        self.assertEqual((row["model"], row["chain"], row["end_insertion"]), ("3", "B", "A"))
        self.assertIsNone(row["called"])

    def test_refuses_mixed_chains_ranges_duplicates_and_inconsistent_set_metadata(self):
        cases = [
            "target,residue_set\nP,A:2;B:4", "target,residue_set\nP,2-6",
            "target,residue_set\nP,2;02", "target,residue_set\nP,2;;6",
            "target,residue_set\nP,-2;6", "target,residue_set\nP,2;4^A;6",
            "target,residue_set,start\nP,2;6,1", "target,residue_set,end\nP,2;6,5",
            "target,residue_set,kind\nP,2;6,interval", "target,residue_set,sequence\nP,2;6,ABCDE",
            "target,residues\nP,2;6",
        ]
        for table in cases:
            with self.subTest(table=table), self.assertRaises(ValueError):
                parse_mapped(table)

    def test_set_member_limits_bound_storage(self):
        positions = ";".join(str(n) for n in range(1, MAX_SET_SIZE + 1))
        with self.assertRaisesRegex(ValueError, "per file"):
            parse_mapped("target,residue_set\n" + ("A," + positions + "\n") * (MAX_TOTAL_MEMBERS // MAX_SET_SIZE + 1))
        with self.assertRaisesRegex(ValueError, "explicit members"):
            parse_mapped("target,residue_set\nA," + positions + ";99999\n")

    def test_ambiguous_or_invalid_coordinates_rejected(self):
        cases = [
            "target,start,chain\nT,1,A", "target,start,coordinate_basis\nT,2,author",
            "target,start,chain,coordinate_basis\nT,2,A,author",
            "target,start,coordinate_basis\nT,1,unknown", "target,start,end\nT,5,4",
            "target,start\nT,0", "target,start\nT,1.5", "target,start\nT,1000000001",
            "target,start,kind\nT,1,discontinuous", "target,start,end,kind\nT,1,3,residue",
            "target,start,end,residue_ids\nT,1,10,1|10", "target,start,chain_id\nT,1,A",
            "target,start,end,positions\nT,1,10,1|10", "target,start,end,sequence\nT,1,2,ß",
            "target,start,end_insertion\nT,2,A", "target,start,end,sequence\nT,2,4,A",
            "target,start,called\nT,1,probably",
        ]
        for table in cases:
            with self.subTest(table=table), self.assertRaises(ValueError):
                parse_mapped(table)

    def test_invalid_scores_mapping_csv_and_bounds(self):
        for score in ("inf", "nan", "1e999", "??", "1_0"):
            with self.subTest(score=score), self.assertRaisesRegex(ValueError, "score"):
                parse_mapped("target,start,score\nT,3," + score)
        for mapping in ({"bogus": "A"}, {"start": "missing"}, {"target": "start"},
                        {"table_type": "guess"}, {"target": 3}):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                parse_mapped("target,start\nT,1\n", mapping)
        for table in ("target,start,start\nA,1,1", 'target,start\n"no close,1',
                      "target,start\nA,1,2", "target,start\nA\x00B,1", "target,start\n" + "A,1\n" * (MAX_ROWS + 1)):
            with self.assertRaises(ValueError):
                parse_mapped(table)
