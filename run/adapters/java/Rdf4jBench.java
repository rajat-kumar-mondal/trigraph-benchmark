// Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
import java.io.File;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import org.eclipse.rdf4j.common.transaction.IsolationLevels;
import org.eclipse.rdf4j.model.Value;
import org.eclipse.rdf4j.query.BindingSet;
import org.eclipse.rdf4j.query.TupleQuery;
import org.eclipse.rdf4j.query.TupleQueryResult;
import org.eclipse.rdf4j.repository.sail.SailRepository;
import org.eclipse.rdf4j.repository.sail.SailRepositoryConnection;
import org.eclipse.rdf4j.rio.RDFFormat;
import org.eclipse.rdf4j.rio.helpers.BasicParserSettings;
import org.eclipse.rdf4j.sail.Sail;
import org.eclipse.rdf4j.sail.lmdb.LmdbStore;
import org.eclipse.rdf4j.sail.lmdb.config.LmdbStoreConfig;
import org.eclipse.rdf4j.sail.nativerdf.NativeStore;

/**
 * RDF4J benchmark program.
 *   load STORE_DIR FILE [lmdb|native]      load an N-Quads or N-Triples file into an on-disk store
 *   one  STORE_DIR JOB_FILE [lmdb|native]  JOB_FILE: line 1 repeats, line 2 row cap, the rest is the query.
 *                                          Prints one JSON line: times, cpu times, rows, first row.
 * The query runs in this JVM, REPEATS times; every result row is turned into one line of text and counted.
 * The default dataset of RDF4J is every statement of every graph, which is the union default graph.
 */
public class Rdf4jBench {
    static Sail open(String dir, String kind) {
        File f = new File(dir);
        return kind.equals("native") ? new NativeStore(f) : new LmdbStore(f, new LmdbStoreConfig("spoc,posc"));   // RDF4J's default indexes, named explicitly
    }

    static long cpuNanos() {
        return ((com.sun.management.OperatingSystemMXBean) ManagementFactory.getOperatingSystemMXBean()).getProcessCpuTime();
    }

    static String esc(String s) {
        StringBuilder b = new StringBuilder();
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c == '\n') b.append("\\n");
            else if (c == '\t') b.append("\\t");
            else if (c < 0x20) b.append(' ');
            else b.append(c);
        }
        return b.toString();
    }

    public static void main(String[] a) throws Exception {
        String mode = a[0], dir = a[1];
        if (mode.equals("load")) {
            String kind = a.length > 3 ? a[3] : "lmdb";
            RDFFormat fmt = a[2].endsWith(".nq") ? RDFFormat.NQUADS : RDFFormat.NTRIPLES;
            SailRepository repo = new SailRepository(open(dir, kind));
            repo.init();
            try (SailRepositoryConnection c = repo.getConnection()) {
                // RDF4J 6.1.0 refuses some valid IRIs when it checks their syntax: a host name whose first label is a
                // number ("https://82.xn--b1aew.xn--p1ai/...") is taken for a broken IPv4 address. With
                // RDF4J_NO_IRI_CHECK set, that one check is switched off for the load, so the store can take data
                // the other stores take. Nothing else is changed (PROTOCOL.md, 2026-12-10).
                if (System.getenv("RDF4J_NO_IRI_CHECK") != null) {
                    c.getParserConfig().set(BasicParserSettings.VERIFY_URI_SYNTAX, false);
                }
                c.begin(IsolationLevels.NONE);
                c.add(new File(a[2]), "", fmt);
                c.commit();
                System.out.println("{\"statements\": " + c.size() + "}");
            }
            repo.shutDown();
            return;
        }
        String kind = a.length > 3 ? a[3] : "lmdb";
        List<String> lines = Files.readAllLines(new File(a[2]).toPath(), StandardCharsets.UTF_8);
        int repeats = Integer.parseInt(lines.get(0).trim());
        int cap = Integer.parseInt(lines.get(1).trim());
        String sparql = String.join("\n", lines.subList(2, lines.size()));
        SailRepository repo = new SailRepository(open(dir, kind));
        repo.init();
        List<Double> times = new ArrayList<>(), cpus = new ArrayList<>();
        long rows = 0;
        boolean capped = false;
        String first = "";
        try (SailRepositoryConnection c = repo.getConnection()) {
            for (int r = 0; r < repeats; r++) {
                long c0 = cpuNanos(), t0 = System.nanoTime();
                TupleQuery q = c.prepareTupleQuery(sparql);
                long n = 0;
                try (TupleQueryResult res = q.evaluate()) {
                    List<String> names = res.getBindingNames();
                    while (res.hasNext()) {
                        BindingSet bs = res.next();
                        StringBuilder line = new StringBuilder();
                        for (String nm : names) {
                            Value v = bs.getValue(nm);
                            line.append(v == null ? "" : v.toString()).append('\t');       // every row becomes one line of text
                        }
                        if (n == 0 && first.isEmpty()) first = line.toString();
                        n++;
                        if (n >= cap) { capped = true; break; }
                    }
                }
                times.add((System.nanoTime() - t0) / 1e9);
                cpus.add((cpuNanos() - c0) / 1e9);
                rows = n;
            }
        }
        repo.shutDown();
        System.out.println("{\"times\": " + times + ", \"cpus\": " + cpus + ", \"rows\": " + rows + ", \"capped\": " + capped
                + ", \"first_row\": \"" + esc(first.length() > 200 ? first.substring(0, 200) : first) + "\"}");
    }
}
